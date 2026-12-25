from odoo.addons.payment_paypal import const
from odoo.addons.payment_paypal.controllers.main import PaypalController


class RecoveryPaypalController(PaypalController):
    def _verify_notification_origin(self, payment_data, provider_sudo):
        result = super()._verify_notification_origin(payment_data, provider_sudo)
        if (payment_data.get("event_type") in const.CAPTURE_WEBHOOK_EVENTS
                and provider_sudo._gt_scope()):
            resource = payment_data.get("resource", {})
            order_id = resource.get("supplementary_data", {}).get("related_ids", {}).get("order_id")
            if order_id and resource.get("id"):
                case = provider_sudo.env["gt.paypal.recovery"].search([
                    ("provider_id", "=", provider_sudo.id),
                    ("company_id", "=", provider_sudo.company_id.id),
                    ("paypal_order_id", "=", order_id),
                    ("transaction_id.provider_reference", "=", order_id),
                ])
                if len(case) == 1:
                    case._observe_capture(resource)
        return result
