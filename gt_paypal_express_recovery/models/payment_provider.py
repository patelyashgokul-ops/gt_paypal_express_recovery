from odoo import api, fields, models
from odoo.exceptions import ValidationError


ADMIN = "base.group_system"
DEFAULTS = {
    "gt_recovery_enabled": False,
    "gt_recovery_verify": True,
    "gt_recovery_capture": False,
    "gt_recovery_age": 10,
    "gt_recovery_limit": 12,
    "gt_recovery_batch": 50,
    "gt_recovery_user_id": False,
    "gt_recovery_notify": True,
}


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    gt_recovery_enabled = fields.Boolean("Track wallet payments", groups=ADMIN, copy=False)
    gt_recovery_verify = fields.Boolean("Automatic status verification", default=True, groups=ADMIN)
    gt_recovery_capture = fields.Boolean("Automatic capture recovery", groups=ADMIN, copy=False)
    gt_recovery_age = fields.Integer("Stale after (minutes)", default=10, groups=ADMIN)
    gt_recovery_limit = fields.Integer("Maximum attempts", default=12, groups=ADMIN)
    gt_recovery_batch = fields.Integer("Batch size", default=50, groups=ADMIN)
    gt_recovery_user_id = fields.Many2one(
        "res.users", "Recovery owner", groups=ADMIN, copy=False, ondelete="restrict",
        domain="[('share', '=', False), ('company_ids', 'in', [company_id])]",
    )
    gt_recovery_notify = fields.Boolean("Recovery notifications", default=True, groups=ADMIN)

    @api.constrains("code", "company_id", *DEFAULTS)
    def _check_recovery_settings(self):
        for provider in self.sudo():
            if provider.code != "paypal" and any(
                (provider[key] or False) != value for key, value in DEFAULTS.items()
            ):
                raise ValidationError(self.env._("Recovery settings require native PayPal."))
            if not (1 <= provider.gt_recovery_age <= 43200
                    and 1 <= provider.gt_recovery_limit <= 100
                    and 1 <= provider.gt_recovery_batch <= 500):
                raise ValidationError(self.env._(
                    "Use 1–43200 minutes, 1–100 attempts and a batch of 1–500."
                ))
            owner = provider.gt_recovery_user_id
            if owner and (owner.share or provider.company_id not in owner.company_ids):
                raise ValidationError(self.env._("Choose an internal user of this company."))

    def _gt_scope(self):
        self.ensure_one()
        if self.code == "paypal" and self.active and self.gt_recovery_enabled:
            merchant = (self.paypal_account_id or "").strip().upper()
            if merchant:
                return (merchant, "live" if self.is_live else "sandbox")
        return None

    @api.constrains("company_id")
    def _check_recovery_company(self):
        for provider in self:
            if self.env["gt.paypal.recovery"].sudo().search_count([
                ("provider_id", "=", provider.id), ("company_id", "!=", provider.company_id.id)
            ], limit=1):
                raise ValidationError(self.env._("A tracked provider cannot change companies."))
