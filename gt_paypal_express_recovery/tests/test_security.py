from psycopg2 import IntegrityError

from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import CASE, RecoveryCommon


@tagged("post_install", "-at_install")
class TestSecurity(RecoveryCommon):
    def history(self, case):
        event = self.env[CASE + ".event"].sudo()._insert_snapshot({
            "recovery_id": case.id, "event_id": "EV1", "event_type": "PAYMENT.CAPTURE.COMPLETED",
            "webhook_id": "HOOK1",
        })
        attempt = self.env[CASE + ".attempt"].sudo()._insert_snapshot({
            "recovery_id": case.id, "attempt_number": 1, "attempt_source": "system",
            "operation_type": "test", "result": "blocked",
        })
        return event, attempt

    def test_19_20_22_roles(self):
        case = self.track()
        viewer = self.user("viewer")
        operator = self.user("operator")
        manager = self.user("manager")
        for record in (case, *self.history(case)):
            for user in (viewer, operator, manager):
                self.assertTrue(record.with_user(user).read(["company_id"]))
                with self.assertRaises(AccessError):
                    record.with_user(user).create({})
                with self.assertRaises(AccessError):
                    record.with_user(user).write({"company_id": False})
            for user in (self.internal_user, self.public_user, self.portal_user):
                with self.assertRaises(AccessError):
                    record.with_user(user).read(["company_id"])
        case.with_user(manager).write({"responsible_user_id": operator.id})
        self.assertEqual(case.responsible_user_id, operator)
        with self.assertRaises(AccessError):
            case.with_user(viewer).write({"responsible_user_id": viewer.id})

    @mute_logger("odoo.sql_db")
    def test_21_companies(self):
        other = self._create_company()
        site = self.env["website"].sudo().create({"name": "Second", "company_id": other.id})
        provider = self._prepare_provider("paypal", company=other, update_values={
            "paypal_account_id": "SELLER01", "paypal_email_account": "seller@example.test",
        })
        self.assertTrue(provider)
        case = self.track(provider=provider, order=self.sale(site))
        self.assertEqual(case.company_id, other)
        self.assertNotEqual(case.provider_id, self.paypal)
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            self.track(case.paypal_order_id)
        first = self.track("OTHER-ORDER")
        self.capture(first)
        self.capture(case)
        self.assertFalse(case.paypal_capture_id)
        self.assertEqual(case.exception_code, "capture_conflict")
        viewer = self.user("viewer")
        multi = self.user("manager", other)
        for record in (case, *self.history(case)):
            self.assertEqual(record.company_id, other)
            for user in (viewer, multi):
                restricted = record.with_user(user).with_context(allowed_company_ids=[self.company.id])
                self.assertFalse(restricted.search([("id", "=", record.id)]))
                with self.assertRaises(AccessError):
                    restricted.read(["company_id"])
            allowed = record.with_user(multi).with_context(allowed_company_ids=[self.company.id, other.id])
            self.assertEqual(allowed.company_id, other)
        with self.assertRaises(AccessError):
            case.with_user(viewer).read(["event_ids", "attempt_ids"])

    def test_24_25_audit(self):
        case = self.track()
        event, attempt = self.history(case)
        self.assertEqual(event.processing_state, "received")
        self.assertFalse(event.verified_at)
        with self.assertRaises(AccessError):
            event.write({"processing_state": "verified"})
        for record in (case, event, attempt):
            with self.assertRaises(AccessError):
                record.sudo().unlink()

    def test_30_33_no_elevation(self):
        case = self.track()
        viewer = self.user("viewer")
        self.assertNotIn("gt_recovery_enabled", self.paypal.with_user(viewer).fields_get())
        for field in ("paypal_access_token", "paypal_client_secret", "gt_recovery_enabled"):
            with self.assertRaises(AccessError):
                self.paypal.with_user(viewer).read([field])
        for record in (case, *self.history(case)):
            exported = str(record.with_user(viewer).read())
            self.assertNotIn("dummy_secret", exported)
            self.assertNotIn("dummy_client_id", exported)
        for source in (case.sale_order_id, case.transaction_id):
            with self.assertRaises(AccessError):
                source.with_user(viewer).read(["display_name"])
