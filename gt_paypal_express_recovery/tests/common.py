from unittest.mock import patch

from odoo.fields import Command
from odoo.tests import new_test_user
from odoo.addons.payment_paypal.tests.common import PaypalCommon
from odoo.addons.payment_paypal.controllers.main import PaypalController

MODULE = "gt_paypal_express_recovery"
CASE = "gt.paypal.recovery"


class RecoveryCommon(PaypalCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enable_process_patcher = False
        cls.paypal.paypal_account_id = "SELLER01"
        cls.product = cls.env["product.product"].create({
            "name": "Wallet test", "list_price": 100, "taxes_id": [Command.clear()],
        })
        cls.website = cls.env["website"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.cases = cls.env[CASE].sudo()

    def setUp(self):
        super().setUp()
        token = patch("odoo.addons.payment.utils.generate_access_token", self._generate_test_access_token)
        token.start()
        self.addCleanup(token.stop)
        mock = patch.object(self.registry["payment.provider"], "_send_api_request", autospec=True)
        self.api_mock = mock.start()
        self.addCleanup(mock.stop)
        self.api_mock.side_effect = AssertionError("Unexpected provider request")

    def user(self, role, *companies):
        return new_test_user(
            self.env, login="recovery_" + role, groups=MODULE + ".group_" + role,
            company_id=self.company.id,
            company_ids=[Command.set([self.company.id] + [c.id for c in companies])],
        )

    def sale(self, website=None):
        site = website or self.website
        return self.env["sale.order"].sudo().with_company(site.company_id).create({
            "website_id": site.id, "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "price_unit": 100})],
        })

    def wallet(self, order=None, provider=None, **values):
        order = order or self.sale()
        provider = provider or self.paypal
        method = provider.with_context(active_test=False).payment_method_ids.filtered(
            lambda pm: pm.code == "paypal"
        )
        return self._create_transaction("redirect", **({
            "reference": "TEST-" + order.name + "-" + str(order.id),
            "provider_id": provider.id, "payment_method_id": method.id,
            "currency_id": order.currency_id.id, "amount": order.amount_total,
            "sale_order_ids": [Command.set(order.ids)],
        } | values))

    def response(self, order_id):
        return dict(self.apm_order_data, id=order_id)

    def checkout(self, tx, order_id="ORDER01"):
        self.api_mock.side_effect = None
        self.api_mock.return_value = self.response(order_id)
        return tx._get_processing_values()

    def track(self, order_id="ORDER01", **kwargs):
        tx = self.wallet(**kwargs)
        tx.provider_id.gt_recovery_enabled = True
        self.checkout(tx, order_id)
        return tx.gt_recovery_ids.ensure_one()

    def notification(self, case, capture_id="CAP01"):
        return {
            "event_type": "PAYMENT.CAPTURE.COMPLETED",
            "resource": {
                "id": capture_id, "status": "COMPLETED",
                "amount": {"currency_code": case.currency_id.name, "value": str(case.expected_amount)},
                "supplementary_data": {"related_ids": {"order_id": case.paypal_order_id}},
            },
        }

    def capture(self, case, capture_id="CAP01"):
        self.api_mock.return_value = {
            "id": case.paypal_order_id, "payment_source": {"paypal": {}},
            "purchase_units": [{
                "reference_id": case.transaction_reference,
                "payments": {"captures": [self.notification(case, capture_id)["resource"]]},
            }],
        }
        PaypalController()._paypal_capture_order(case.transaction_id)
