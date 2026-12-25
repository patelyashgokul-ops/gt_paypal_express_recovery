from unittest.mock import patch

from odoo.tests import tagged
from odoo.addons.payment_paypal.controllers.main import PaypalController

from ..controllers import RecoveryPaypalController
from .common import RecoveryCommon


@tagged("post_install", "-at_install")
class TestNative(RecoveryCommon):
    def test_08_exclusions(self):
        self.paypal.gt_recovery_enabled = True
        for vals in ({"operation": "online_token"}, {"operation": "validation"},
                     {"operation": "offline"}, {"operation": "online_direct"},
                     {"tokenize": True}, {"amount": 50}, {"sale_order_ids": []},
                     {"sale_order_ids": [(6, 0, (self.sale() | self.sale()).ids)]},
                     {"payment_method_id": self.paypal.with_context(active_test=False)
                      .payment_method_ids.filtered(lambda p: p.code == "card").id}):
            with self.subTest(vals=vals):
                tx = self.wallet(**vals)
                self.api_mock.side_effect = None
                self.api_mock.return_value = self.response("EXCLUDED")
                self.assertEqual(tx._paypal_create_order()["id"], "EXCLUDED")
                self.assertFalse(tx.gt_recovery_ids)
        tx = self.wallet()
        payload = tx._paypal_prepare_order_payload()
        payload["intent"] = "AUTHORIZE"
        tx._paypal_create_order(payload)
        payload["intent"] = "CAPTURE"
        payload["purchase_units"] *= 2
        tx._paypal_create_order(payload)
        self.assertFalse(tx.gt_recovery_ids)

    def test_27_29_native_only(self):
        tx = self.wallet()
        values = self.checkout(tx)
        self.assertIn("redirect_form_html", values)
        self.assertEqual(tx.provider_reference, "ORDER01")
        self.assertFalse(tx.gt_recovery_ids)
        self.assertEqual(self.api_mock.call_count, 1)
        self.assertEqual(self.api_mock.call_args.args[1:3], ("POST", "/v2/checkout/orders"))
        self.paypal.gt_recovery_capture = True
        before = self.env["account.payment"].search_count([])
        case = self.track()
        self.assertEqual(self.api_mock.call_count, 2)
        self.assertEqual(self.api_mock.call_args.args[2], "/v2/checkout/orders")
        self.assertEqual(case.transaction_id.state, "draft")
        self.assertEqual(case.sale_order_id.state, "draft")
        self.assertEqual(len(case.sale_order_id.transaction_ids), 1)
        self.assertEqual(self.env["account.payment"].search_count([]), before)
        self.assertFalse(case.attempt_ids)
        self.assertFalse(case.event_ids)

    def test_28_other_provider(self):
        tx = self._create_transaction("redirect", provider_id=self.dummy_provider.id)
        self.assertEqual(tx._get_processing_values()["provider_code"], "none")
        self.assertFalse(tx.gt_recovery_ids)
        self.api_mock.assert_not_called()

    def test_missing_identity_and_legacy(self):
        self.paypal.gt_recovery_enabled = True
        tx = self.wallet()
        self.paypal.paypal_account_id = False
        self.checkout(tx)
        self.assertFalse(tx.gt_recovery_ids)
        self.paypal.paypal_account_id = "SELLER01"
        tx._record({"id": "AMBIGUOUS", "status": "APPROVED", "txn_type": "CAPTURE"})
        self.assertFalse(tx.gt_recovery_ids)

    def test_disabled_after_creation(self):
        case = self.track()
        self.paypal.gt_recovery_enabled = False
        self.capture(case)
        self.assertFalse(case.paypal_capture_id)
        self.assertEqual(case.paypal_order_id, "ORDER01")
        self._run_processing()
        self.assertEqual(case.transaction_id.state, "done")
        self.assertEqual(case.transaction_id.provider_reference, "CAP01")

    def test_verified_callback_only(self):
        case = self.track()
        controller = RecoveryPaypalController()
        data = self.notification(case)
        with patch.object(PaypalController, "_verify_notification_origin") as verify:
            verify.side_effect = ValueError("Unverified")
            with self.assertRaises(ValueError):
                controller._verify_notification_origin(data, self.paypal)
            self.assertFalse(case.paypal_capture_id)
            verify.side_effect = None
            for _ in range(2):
                controller._verify_notification_origin(data, self.paypal)
            self.assertEqual(case.paypal_capture_id, "CAP01")
            self.assertEqual(case.transaction_id.state, "draft")
            self.assertEqual(len(case.transaction_id.gt_recovery_ids), 1)
