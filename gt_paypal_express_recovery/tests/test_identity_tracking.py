from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger
from odoo.addons.payment import utils

from .common import RecoveryCommon


@tagged("post_install", "-at_install")
class TestIdentity(RecoveryCommon):
    def test_07_09_link_once(self):
        case = self.track()
        tx = case.transaction_id
        self.assertEqual(case.sale_order_id, tx.sale_order_ids)
        self.assertEqual(case.expected_amount, tx.amount)
        self.assertEqual(case.capture_request_id, utils.generate_idempotency_key(tx, "capture_order"))
        self.assertEqual(case.merchant_identity, "SELLER01")
        with self.assertRaises(UserError):
            tx._get_processing_values()
        self.assertEqual(tx.state, "draft")
        self.assertEqual(self.api_mock.call_count, 1)
        self.assertEqual(self.cases.search([("transaction_id", "=", tx.id)]), case)

    def test_10_11_native_replacement(self):
        case = self.track()
        tx = case.transaction_id
        self.assertEqual(tx.provider_reference, "ORDER01")
        self.capture(case)
        self.assertEqual(self.api_mock.call_args.kwargs["idempotency_key"], case.capture_request_id)
        self.assertEqual(tx.state, "draft")
        self.assertTrue(self.env["payment.data"].sudo().search_count([("transaction_id", "=", tx.id)]))
        self._run_processing()
        self.assertEqual(tx.state, "done")
        self.assertEqual(tx.provider_reference, "CAP01")
        self.assertEqual((case.paypal_order_id, case.paypal_capture_id), ("ORDER01", "CAP01"))
        self.assertEqual(case.state, "awaiting_payment")

    @mute_logger("odoo.sql_db")
    def test_12_13_unique(self):
        case = self.track()
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            self.track()
        other = self.track("ORDER02")
        self.capture(case)
        self.env.flush_all()
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            other._update_snapshot({"paypal_capture_id": case.paypal_capture_id})
            self.env.flush_all()
        self.capture(other)
        self.assertFalse(other.paypal_capture_id)
        self.assertEqual(other.state, "manual_review")
        self.assertEqual(other.exception_code, "capture_conflict")
        self.assertTrue(self.env["payment.data"].sudo().search_count([
            ("transaction_id", "=", other.transaction_id.id),
        ]))

    def test_14_scope(self):
        sandbox = self.track()
        self.capture(sandbox)
        self.paypal.is_live = True
        live = self.track()
        self.capture(live)
        self.assertEqual(sandbox.environment, "sandbox")
        self.assertEqual(live.environment, "live")
        self.assertEqual(live.paypal_capture_id, sandbox.paypal_capture_id)
        self.paypal.paypal_account_id = "OTHER"
        self.assertEqual(live.merchant_identity, "SELLER01")
        self.capture(live)
        self.assertEqual(live.state, "manual_review")

    def test_15_16_17_origin(self):
        case = self.track()
        other = self._create_company()
        tx = case.transaction_id.with_context(payment_safe_write=True)
        with self.assertRaises(ValidationError):
            case.website_id.company_id = other
        with self.assertRaises(ValidationError):
            tx.provider_id = self.dummy_provider
        with self.assertRaises(ValidationError):
            tx.sale_order_ids = self.sale()
        with self.assertRaises(ValidationError):
            tx.amount = 1

    def test_18_23_26_immutable(self):
        case = self.track()
        for field, value in (("state", "recovered"), ("paypal_order_id", "OTHER"),
                             ("expected_amount", 1), ("paypal_capture_id", "X"),
                             ("company_id", False), ("transaction_reference", "bad")):
            with self.assertRaises(AccessError):
                case.with_context(payment_safe_write=True).write({field: value})
        with self.assertRaises(ValidationError):
            case._transition("recovered", "capture_conflict")
        case._transition("manual_review", "capture_conflict")
        self.assertEqual(case.transaction_id.state, "draft")
        self.assertFalse(case.recovered_at)
