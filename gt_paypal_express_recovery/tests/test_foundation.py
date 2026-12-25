from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import CASE, MODULE, RecoveryCommon


@tagged("post_install", "-at_install")
class TestFoundation(RecoveryCommon):
    def test_01_02_34_install_and_upgrade(self):
        module = self.env["ir.module.module"]._get(MODULE)
        self.assertEqual(module.state, "installed")
        self.assertEqual(module.license, "OPL-1")
        self.assertTrue(module.application)
        self.assertFalse(module.auto_install)
        self.assertEqual(set(module.dependencies_id.mapped("name")),
                         {"payment", "payment_paypal", "sale", "website", "website_sale"})
        self.assertTrue(all(d.state == "installed" for d in module.dependencies_id))
        self.assertIn(CASE + ".event", self.env)
        self.assertIn(CASE + ".attempt", self.env)

    def test_03_04_defaults(self):
        p = self.paypal
        self.assertFalse(p.gt_recovery_enabled)
        self.assertFalse(p.gt_recovery_capture)
        self.assertTrue(p.gt_recovery_verify and p.gt_recovery_notify)
        self.assertEqual((p.gt_recovery_age, p.gt_recovery_limit, p.gt_recovery_batch), (10, 12, 50))

    def test_05_limits(self):
        for key in ("age", "limit", "batch"):
            for value in (0, -1, 50000):
                with self.subTest(key=key, value=value), self.assertRaises(ValidationError):
                    self.paypal.write({"gt_recovery_" + key: value})

    def test_06_provider(self):
        with self.assertRaises(ValidationError):
            self.dummy_provider.gt_recovery_enabled = True

    def test_31_32_views_and_menus(self):
        viewer = self.user("viewer")
        from odoo.fields import Command
        self.admin_user.group_ids = [Command.link(self.env.ref(MODULE + ".group_viewer").id)]
        menus = self.env["ir.ui.menu"].with_user(viewer)._visible_menu_ids()
        for i in range(3):
            menu = self.env.ref(f"{MODULE}.menu_{i}")
            self.assertIn(menu.id, menus)
            action = self.env.ref(f"{MODULE}.action_{i}")
            self.assertEqual(menu.action, action)
            model = self.env[action.res_model].with_user(viewer)
            for kind in ("list", "form", "search"):
                self.assertTrue(model.get_view(view_type=kind)["arch"])
            self.assertTrue(model.has_access("read"))
        for name, view in (("payment.provider", "payment.payment_provider_form"),
                           ("payment.transaction", "payment.payment_transaction_form"),
                           ("sale.order", "sale.view_order_form")):
            arch = self.env[name].with_user(self.admin_user).get_view(self.env.ref(view).id, "form")["arch"]
            self.assertIn("gt_recovery", arch, name)

    def test_35_no_jobs(self):
        self.assertFalse(self.env["ir.model.data"].search_count([
            ("module", "=", MODULE), ("model", "=", "ir.cron"),
        ]))
