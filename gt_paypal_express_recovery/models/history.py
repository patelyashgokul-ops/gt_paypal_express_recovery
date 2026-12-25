from odoo import fields, models

from .recovery import SOURCES, STATES


class RecoveryHistory(models.AbstractModel):
    _name = "gt.paypal.history"
    _inherit = "gt.paypal.protected"
    _description = "PayPal case history"
    _check_company_auto = True

    recovery_id = fields.Many2one("gt.paypal.recovery", required=True, ondelete="restrict",
                                  check_company=True, index=True)
    company_id = fields.Many2one(related="recovery_id.company_id", store=True, index=True)
    provider_id = fields.Many2one(related="recovery_id.provider_id", store=True)
    transaction_id = fields.Many2one(related="recovery_id.transaction_id", store=True)
    environment = fields.Selection(related="recovery_id.environment", store=True)
    merchant_identity = fields.Char(related="recovery_id.merchant_identity", store=True)
    sanitized_error = fields.Char()


class RecoveryEvent(models.Model):
    _name = "gt.paypal.recovery.event"
    _inherit = "gt.paypal.history"
    _description = "PayPal notification"
    _rec_name = "event_id"
    _order = "received_at desc, id desc"

    event_id = fields.Char("Event ID", required=True)
    webhook_id = fields.Char("Webhook ID", required=True)
    event_type = fields.Char(required=True)
    event_resource_id = fields.Char()
    received_at = fields.Datetime(required=True, default=fields.Datetime.now)
    verified_at = fields.Datetime()
    processing_state = fields.Selection(
        [("received", "Received"), ("verified", "Verified"), ("processed", "Processed")],
        default="received", required=True,
    )
    processed_at = fields.Datetime()
    payload_fingerprint = fields.Char()
    sanitized_summary = fields.Char()

    _verified_event = models.UniqueIndex(
        "(merchant_identity, environment, webhook_id, event_id) WHERE verified_at IS NOT NULL"
    )
    _untrusted = models.Constraint(
        "CHECK(processing_state = 'received' AND verified_at IS NULL AND processed_at IS NULL)"
    )


class RecoveryAttempt(models.Model):
    _name = "gt.paypal.recovery.attempt"
    _inherit = "gt.paypal.history"
    _description = "PayPal recovery attempt"
    _rec_name = "recovery_id"
    _order = "started_at desc, id desc"

    attempt_number = fields.Integer(required=True)
    attempt_source = fields.Selection(SOURCES, required=True)
    initiating_user_id = fields.Many2one("res.users", check_company=True, ondelete="restrict")
    started_at = fields.Datetime(required=True, default=fields.Datetime.now)
    finished_at = fields.Datetime()
    previous_state = fields.Selection(STATES)
    resulting_state = fields.Selection(STATES)
    operation_type = fields.Char(required=True)
    result = fields.Selection([(x, x.title()) for x in (
        "started", "verified", "no_change", "deferred", "failed", "blocked", "recovered"
    )], required=True)
    provider_status = fields.Char()
    http_status = fields.Integer("HTTP status")
    provider_debug_reference = fields.Char()
    request_correlation_id = fields.Char()

    _number = models.Constraint("UNIQUE(recovery_id, attempt_number)")
    _positive = models.Constraint("CHECK(attempt_number > 0)")
    _inactive = models.Constraint("CHECK(result IN ('blocked', 'deferred', 'failed', 'no_change'))")
