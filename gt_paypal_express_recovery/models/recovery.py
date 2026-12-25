import hashlib
import json
from math import isfinite

from psycopg2.errors import UniqueViolation

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

STATES = [
    ("awaiting_payment", "Awaiting payment"), ("verifying", "Verifying"),
    ("approved_uncaptured", "Approved, uncaptured"), ("capture_pending", "Capture pending"),
    ("processing", "Processing"), ("recovered", "Recovered"), ("failed", "Failed"),
    ("manual_review", "Manual review"), ("closed", "Closed"),
]
SOURCES = [(key, key.title()) for key in ("browser", "webhook", "scheduler", "manual", "system")]
ENVIRONMENTS = [("sandbox", "Sandbox"), ("live", "Live")]
VIEWER = "gt_paypal_express_recovery.group_viewer"


class ProtectedRecord(models.AbstractModel):
    _name = "gt.paypal.protected"
    _description = "Protected PayPal records"

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(self.env._("Only internal tracking can create recovery records."))

    def write(self, vals):
        raise AccessError(self.env._("Recovery records are protected."))

    @api.ondelete(at_uninstall=False)
    def _protect_history(self):
        raise AccessError(self.env._("Recovery history cannot be deleted."))

    @api.model
    def _insert_snapshot(self, values):
        # Remove RPC defaults, including relational commands, before ORM insertion.
        clean = self.with_context({})
        return super(ProtectedRecord, clean).create(values)

    def _update_snapshot(self, values):
        return super().write(values)


class Recovery(models.Model):
    _name = "gt.paypal.recovery"
    _inherit = "gt.paypal.protected"
    _description = "PayPal recovery case"
    _rec_name = "transaction_reference"
    _order = "first_seen_at desc, id desc"
    _check_company_auto = True

    transaction_id = fields.Many2one("payment.transaction", required=True, ondelete="restrict", check_company=True)
    sale_order_id = fields.Many2one("sale.order", required=True, ondelete="restrict", check_company=True, index=True)
    provider_id = fields.Many2one("payment.provider", required=True, ondelete="restrict", check_company=True)
    company_id = fields.Many2one("res.company", required=True, ondelete="restrict", index=True)
    website_id = fields.Many2one("website", required=True, ondelete="restrict", check_company=True)
    environment = fields.Selection(ENVIRONMENTS, required=True)
    merchant_identity = fields.Char(required=True)
    transaction_reference = fields.Char(required=True, index=True)
    paypal_order_id = fields.Char("PayPal Order ID", required=True)
    paypal_capture_id = fields.Char("PayPal Capture ID")
    capture_request_id = fields.Char("Capture request ID", required=True)
    currency_id = fields.Many2one("res.currency", required=True, ondelete="restrict")
    expected_amount = fields.Monetary(required=True)
    expected_order_total = fields.Monetary(required=True)
    order_snapshot_fingerprint = fields.Char(required=True)
    verified_capture_amount = fields.Monetary()
    verified_currency_code = fields.Char()
    provider_order_status = fields.Char()
    provider_capture_status = fields.Char()
    state = fields.Selection(STATES, default="awaiting_payment", required=True, index=True)
    exception_code = fields.Char()
    exception_message = fields.Text()
    first_seen_at = fields.Datetime(default=fields.Datetime.now, required=True)
    last_checked_at = fields.Datetime()
    next_retry_at = fields.Datetime()
    retry_count = fields.Integer(default=0, required=True)
    recovery_source = fields.Selection(SOURCES, required=True)
    recovered_at = fields.Datetime()
    responsible_user_id = fields.Many2one("res.users", check_company=True, ondelete="restrict")
    resolved_by_id = fields.Many2one("res.users", ondelete="restrict", check_company=True)
    resolved_at = fields.Datetime()
    resolution_note = fields.Text()
    event_ids = fields.One2many("gt.paypal.recovery.event", "recovery_id")
    attempt_ids = fields.One2many("gt.paypal.recovery.attempt", "recovery_id")

    _transaction = models.Constraint("UNIQUE(transaction_id)", "Transaction already tracked.")
    _order_identity = models.Constraint(
        "UNIQUE(merchant_identity, environment, paypal_order_id)", "Conflicting PayPal order."
    )
    _capture_identity = models.Constraint(
        "UNIQUE(merchant_identity, environment, paypal_capture_id)", "Conflicting PayPal capture."
    )
    _amount = models.Constraint("CHECK(expected_amount > 0 AND expected_order_total = expected_amount)")
    _retries = models.Constraint("CHECK(retry_count >= 0)")
    _phase_one = models.Constraint("CHECK(state IN ('awaiting_payment', 'manual_review'))")

    def write(self, vals):
        if (set(vals) != {"responsible_user_id"}
                or not self.env.user.has_group("gt_paypal_express_recovery.group_manager")):
            return super().write(vals)
        self.check_access("write")
        owner = self.env["res.users"].browse(vals["responsible_user_id"])
        if owner and (owner.share or any(c.company_id not in owner.company_ids for c in self)):
            raise ValidationError(self.env._("Choose an internal user of the case company."))
        return self._update_snapshot(vals)

    @api.constrains("transaction_id", "sale_order_id", "provider_id", "company_id",
                    "website_id", "currency_id", "expected_amount", "transaction_reference",
                    "environment", "merchant_identity")
    def _check_origin(self):
        for case in self:
            tx, order = case.transaction_id, case.sale_order_id
            if (tx.provider_id != case.provider_id or tx.sale_order_ids != order
                    or order.website_id != case.website_id
                    or any(record.company_id != case.company_id for record in (
                        tx, order, case.website_id, case.provider_id))
                    or tx.currency_id != case.currency_id or order.currency_id != case.currency_id
                    or tx.reference != case.transaction_reference
                    or case.provider_id._gt_scope() != (case.merchant_identity, case.environment)
                    or case.currency_id.compare_amounts(tx.amount, case.expected_amount)
                    or case.currency_id.compare_amounts(order.amount_total, case.expected_amount)):
                raise ValidationError(self.env._("Inconsistent PayPal recovery origin."))

    @api.model
    def _fingerprint(self, order):
        snapshot = [order.id, order.company_id.id, order.website_id.id, order.currency_id.id,
                    order.partner_id.id, order.partner_shipping_id.id, order.partner_invoice_id.id,
                    order.amount_total, order.amount_tax,
                    sorted((line.id, line.product_id.id, line.product_uom_qty, line.price_unit,
                            line.discount, line.price_total, str(line.write_date))
                           for line in order.order_line)]
        return hashlib.sha256(json.dumps(snapshot).encode()).hexdigest()

    def _transition(self, target, code):
        self.ensure_one()
        if (self.state, target) != ("awaiting_payment", "manual_review"):
            raise ValidationError(self.env._("This recovery transition is unavailable."))
        if code not in {"capture_conflict", "scope_changed", "amount_mismatch"}:
            raise ValidationError(self.env._("Unknown review reason."))
        self._update_snapshot({"state": target, "exception_code": code})

    def _observe_capture(self, capture):
        self.ensure_one()
        capture_id = capture.get("id")
        if not capture_id or self.state != "awaiting_payment":
            return
        if self.provider_id._gt_scope() != (self.merchant_identity, self.environment):
            self._transition("manual_review", "scope_changed")
            return
        if self.paypal_capture_id and self.paypal_capture_id != capture_id:
            self._transition("manual_review", "capture_conflict")
            return
        amount = capture.get("amount") or {}
        try:
            value = float(amount.get("value"))
        except (ValueError, TypeError, OverflowError):
            value = None
        if (amount.get("currency_code") != self.currency_id.name
                or value is None or not isfinite(value)
                or self.currency_id.compare_amounts(value, self.expected_amount)
                or capture.get("final_capture") is False):
            self._transition("manual_review", "amount_mismatch")
            return
        if not self.paypal_capture_id:
            # Preserve the native payment.data queue even on a concurrent identity collision.
            try:
                with self.env.cr.savepoint():
                    self._update_snapshot({
                        "paypal_capture_id": capture_id, "provider_capture_status": capture.get("status"),
                    })
                    self.flush_recordset(["paypal_capture_id"])
            except UniqueViolation as exc:
                if exc.diag.constraint_name != self._capture_identity.full_name(self):
                    raise
                self._transition("manual_review", "capture_conflict")
