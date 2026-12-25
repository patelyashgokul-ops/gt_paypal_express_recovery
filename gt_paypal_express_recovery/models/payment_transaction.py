from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.addons.payment import utils

from .recovery import VIEWER


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    gt_recovery_ids = fields.One2many(
        "gt.paypal.recovery", "transaction_id", groups=VIEWER, readonly=True, copy=False,
    )

    def _gt_wallet_scope(self):
        self.ensure_one()
        if (self.provider_code != "paypal" or self.payment_method_code != "paypal"
                or self.operation != "online_redirect" or self.token_id or self.tokenize
                or self.source_transaction_id or self.payment_method_id.provider_id != self.provider_id):
            return None
        return self.provider_id.sudo()._gt_scope()

    def _paypal_create_order(self, payload=None):
        scope = self._gt_wallet_scope()
        if not scope:
            return super()._paypal_create_order(payload=payload)
        tx = self.sudo()
        if tx.gt_recovery_ids:
            # Native rendering translates ValidationError into a payment error.
            raise UserError(self.env._("This checkout already has a PayPal order."))
        order = tx.sale_order_ids
        if (tx.provider_reference or tx.is_live != tx.provider_id.is_live
                or tx.state != "draft" or len(order) != 1
                or not order.website_id or order.state not in ("draft", "sent")
                or order.company_id != tx.company_id or order.website_id.company_id != tx.company_id
                or order.currency_id != tx.currency_id or tx.amount <= 0
                or not tx.currency_id.is_zero(order.amount_paid)
                or tx.currency_id.compare_amounts(order.amount_total, tx.amount)
                or any(order[field] for field in ("is_subscription", "subscription_id")
                       if field in order._fields)):
            return super()._paypal_create_order(payload=payload)

        payload = payload or self._paypal_prepare_order_payload()
        units = payload.get("purchase_units") or []
        source = payload.get("payment_source") or {}
        unit = units[0] if len(units) == 1 else {}
        amount = unit.get("amount") or {}
        if (payload.get("intent") != "CAPTURE" or set(source) != {"paypal"}
                or "vault_id" in source["paypal"] or "stored_credential" in source["paypal"]
                or "vault" in source["paypal"].get("attributes", {})
                or unit.get("reference_id") != tx.reference
                or amount.get("currency_code") != tx.currency_id.name
                or amount.get("value") != str(tx.amount)
                or unit.get("payee", {}).get("email_address") != tx.provider_id.paypal_email_account):
            return super()._paypal_create_order(payload=payload)

        response = super()._paypal_create_order(payload=payload)
        if response.get("id"):
            cases = tx.env["gt.paypal.recovery"]
            cases._insert_snapshot({
                "transaction_id": tx.id, "transaction_reference": tx.reference,
                "sale_order_id": order.id, "provider_id": tx.provider_id.id,
                "company_id": tx.company_id.id, "website_id": order.website_id.id,
                "environment": scope[1], "merchant_identity": scope[0],
                "paypal_order_id": response["id"], "provider_order_status": response.get("status"),
                "capture_request_id": utils.generate_idempotency_key(tx, scope="capture_order"),
                "currency_id": tx.currency_id.id, "expected_amount": tx.amount,
                "expected_order_total": order.amount_total,
                "order_snapshot_fingerprint": cases._fingerprint(order),
                "responsible_user_id": tx.provider_id.gt_recovery_user_id.id,
                "recovery_source": "browser",
            })
        return response

    def _record(self, payment_data):
        result = super()._record(payment_data)
        if (self.provider_code == "paypal" and isinstance(payment_data, dict)
                and payment_data.get("txn_type") == "CAPTURE" and self._gt_wallet_scope()):
            case = self.sudo().gt_recovery_ids
            units = payment_data.get("purchase_units") or []
            if (case and self.provider_reference == case.paypal_order_id and len(units) == 1
                    and units[0].get("reference_id") == case.transaction_reference):
                captures = units[0].get("payments", {}).get("captures", [])
                if len(captures) == 1 and captures[0].get("id") == payment_data.get("id"):
                    case._observe_capture(captures[0])
        return result

    @api.constrains("provider_id", "sale_order_ids", "currency_id", "reference", "amount", "is_live")
    def _check_gt_origin(self):
        for tx in self.sudo().filtered("gt_recovery_ids"):
            case = tx.gt_recovery_ids
            if (tx.provider_id != case.provider_id or tx.sale_order_ids != case.sale_order_id
                    or tx.currency_id != case.currency_id or tx.reference != case.transaction_reference
                    or tx.is_live != (case.environment == "live") or tx.amount != case.expected_amount):
                raise ValidationError(self.env._("Cannot reassign a tracked payment."))
