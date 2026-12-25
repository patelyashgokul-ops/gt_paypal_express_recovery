from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .recovery import VIEWER


class SaleOrder(models.Model):
    _inherit = "sale.order"

    gt_recovery_ids = fields.One2many(
        "gt.paypal.recovery", "sale_order_id", groups=VIEWER, readonly=True, copy=False,
    )

    @api.constrains("company_id", "website_id", "currency_id", "transaction_ids")
    def _check_gt_origin(self):
        for order in self.sudo():
            for case in order.gt_recovery_ids:
                if (case.company_id != order.company_id or case.website_id != order.website_id
                        or case.currency_id != order.currency_id
                        or case.transaction_id not in order.transaction_ids):
                    raise ValidationError(self.env._("Cannot reassign a tracked order."))


class Website(models.Model):
    _inherit = "website"

    @api.constrains("company_id")
    def _check_gt_company(self):
        for website in self:
            if self.env["gt.paypal.recovery"].sudo().search_count([
                ("website_id", "=", website.id), ("company_id", "!=", website.company_id.id)
            ], limit=1):
                raise ValidationError(self.env._("A tracked website cannot change companies."))
