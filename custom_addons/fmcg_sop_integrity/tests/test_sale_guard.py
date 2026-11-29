from unittest.mock import patch

from dateutil.relativedelta import relativedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError

from .common import FmcgCommon


class TestSaleGuard(FmcgCommon):

    def _product(self, cost, price, name='Plain Product', cap=0):
        return self.env['product.product'].create({
            'name': name, 'type': 'consu', 'uom_id': self.uom_unit.id,
            'uom_po_id': self.uom_unit.id, 'standard_price': cost,
            'list_price': price, 'fmcg_forecast_cap': cap,
        })

    def _so(self, qty, price, uom=None, product=None, partner=None):
        product = product or self.product_uht
        return self.env['sale.order'].with_user(self.salesman).create({
            'partner_id': (partner or self.customer_mt).id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'product_uom_qty': qty,
                'price_unit': price,
                'product_uom': (uom or product.uom_id).id,
            })],
        })

    def _confirmed(self, qty, partner=None):
        so = self._so(qty, 4000, partner=partner)
        so.action_confirm()
        self.assertEqual(so.state, 'sale')
        return so

    def _approve_via_register(self, so):
        # blocked by the sale guard, requested by the salesman, approved by a manager
        self._assert_blocked(so.action_confirm)
        rows = self._exceptions(so)
        rows[0].with_user(self.salesman).action_request_override()
        rows[0].with_user(self.sale_manager).action_approve()
        self.assertTrue(so.is_sop_manager_approved)
        return rows

    def _rules(self, so):
        return self._exceptions(so).mapped('rule')

    def test_low_margin_blocked(self):
        so = self._so(1, 3200)
        msg = self._assert_blocked(so.action_confirm)
        self.assertIn('margin 6.25% < 8.00%', msg)
        self.assertEqual(so.state, 'draft')
        self.assertEqual(self._rules(so), ['margin'])

    def test_margin_exactly_8_passes(self):
        product = self._product(92, 100)
        so = self._so(1, 100, product=product)
        so.action_confirm()
        self.assertEqual(so.state, 'sale')
        self.assertFalse(self._exceptions(so))

    def test_zero_cost_blocked(self):
        product = self._product(0, 100)
        so = self._so(1, 100, product=product)
        self._assert_blocked(so.action_confirm)
        self.assertEqual(self._rules(so), ['zero_cost'])

    def test_service_line_ignored(self):
        service = self.env['product.product'].create({
            'name': 'Delivery Service', 'type': 'service', 'standard_price': 0,
            'list_price': 50,
        })
        so = self._so(1, 4000)
        so.order_line = [(0, 0, {'product_id': service.id, 'product_uom_qty': 1,
                                 'price_unit': 50})]
        so.action_confirm()
        self.assertEqual(so.state, 'sale')
        self.assertFalse(self._exceptions(so))

    def test_forecast_month_sum_blocked(self):
        self._confirmed(100)
        so = self._so(60, 4000)
        self._assert_blocked(so.action_confirm)
        rows = self._exceptions(so)
        self.assertEqual(rows.rule, 'forecast')
        self.assertEqual(rows.measured_value, 160)
        self.assertEqual(rows.threshold, 150)
        self.assertEqual(rows.product_id, self.product_uht)

    def test_forecast_at_limit_passes(self):
        self._confirmed(100)
        so = self._so(50, 4000)
        so.action_confirm()
        self.assertEqual(so.state, 'sale')

    def test_forecast_uom_converted(self):
        # 13 dozen = 156 units > 150; 12 dozen = 144 units <= 150
        blocked = self._so(13, 48000, uom=self.uom_dozen)
        self._assert_blocked(blocked.action_confirm)
        self.assertEqual(self._exceptions(blocked).measured_value, 156)
        ok = self._so(12, 48000, uom=self.uom_dozen)
        ok.action_confirm()
        self.assertEqual(ok.state, 'sale')

    def test_forecast_other_month_excluded(self):
        old = self._confirmed(100)
        old.sudo().write({'date_order': fields.Datetime.now() - relativedelta(months=1)})
        self.env.flush_all()
        so = self._so(100, 4000)
        so.action_confirm()
        self.assertEqual(so.state, 'sale')

    def test_forecast_other_customer_excluded(self):
        other = self.env['res.partner'].create({'name': 'Other Customer', 'is_company': True})
        self._confirmed(100, partner=other)
        so = self._so(100, 4000)
        so.action_confirm()
        self.assertEqual(so.state, 'sale')

    def test_manager_approval_skips_guard(self):
        so = self._so(1, 3200)
        self._approve_via_register(so)
        so.action_confirm()
        self.assertEqual(so.state, 'sale')

    def test_manager_direct_write_refused(self):
        so = self._so(1, 3200)
        with self.assertRaises(AccessError):
            so.with_user(self.sale_manager).write({'is_sop_manager_approved': True})
        self.assertFalse(so.is_sop_manager_approved)

    def test_salesman_cannot_self_approve(self):
        so = self._so(1, 3200)
        with self.assertRaises(AccessError):
            so.with_user(self.salesman).write({'is_sop_manager_approved': True})
        self.assertFalse(so.is_sop_manager_approved)

    def test_line_edit_resets_approval(self):
        so = self._so(1, 3200)
        self._approve_via_register(so)
        so.write({'order_line': [(1, so.order_line.id, {'product_uom_qty': 2})]})
        self.assertFalse(so.is_sop_manager_approved)

    def test_batch_confirm_logs_only_bad_order(self):
        good = self._so(1, 4000)
        bad = self._so(1, 3200)
        self._assert_blocked((good | bad).action_confirm)
        self.assertEqual(good.state, 'draft')
        self.assertFalse(self._exceptions(good))
        self.assertEqual(self._rules(bad), ['margin'])

    def test_forecast_counts_other_salesmen_orders(self):
        other = self._create_user('fmcg_salesman2', ['sales_team.group_sale_salesman'])
        so = self.env['sale.order'].with_user(other).create({
            'partner_id': self.customer_mt.id,
            'order_line': [(0, 0, {'product_id': self.product_uht.id,
                                   'product_uom_qty': 100, 'price_unit': 4000})],
        })
        so.action_confirm()
        self.env.flush_all()
        new = self._so(60, 4000)
        self._assert_blocked(new.action_confirm)
        self.assertEqual(self._rules(new), ['forecast'])

    def test_salesman_cannot_create_preapproved(self):
        with self.assertRaises(AccessError):
            self.env['sale.order'].with_user(self.salesman).create({
                'partner_id': self.customer_mt.id,
                'is_sop_manager_approved': True,
            })

    def test_direct_line_edit_resets_approval(self):
        so = self._so(1, 3200)
        self._approve_via_register(so)
        so.order_line.write({'price_unit': 4000})
        self.assertFalse(so.is_sop_manager_approved)

    def test_partner_change_resets_approval(self):
        so = self._so(1, 3200)
        self._approve_via_register(so)
        other = self.env['res.partner'].create({'name': 'Other Customer', 'is_company': True})
        so.write({'partner_id': other.id})
        self.assertFalse(so.is_sop_manager_approved)

    def test_cost_change_resets_approval(self):
        so = self._so(1, 3200)
        self._approve_via_register(so)
        so.order_line.write({'purchase_price': 2000})
        self.assertFalse(so.is_sop_manager_approved)

    def test_batch_confirm_sums_forecast_across_orders(self):
        first = self._so(100, 4000)
        second = self._so(100, 4000)
        self._assert_blocked((first | second).action_confirm)
        self.assertEqual((first | second).mapped('state'), ['draft', 'draft'])
        self.assertEqual(self._rules(second), ['forecast'])
        self.assertEqual(self._exceptions(second).measured_value, 200)
        self.assertFalse(self._exceptions(first))

    def test_logging_error_keeps_block_message(self):
        so = self._so(1, 3200)
        model = self.registry['fmcg.sop.exception']
        with patch.object(model, 'create', side_effect=ValueError('boom')), \
                self.assertLogs('odoo.addons.fmcg_sop_integrity.models.sop_exception', 'ERROR'):
            msg = self._assert_blocked(so.action_confirm)
        self.assertIn('margin 6.25% < 8.00%', msg)

    @freeze_time('2026-11-15 05:00:00')
    def test_forecast_month_bound_uses_user_tz(self):
        self.salesman.sudo().tz = 'Asia/Jakarta'
        old = self._confirmed(100)
        # 1 Nov 00:30 Jakarta == 31 Oct 17:30 UTC: still November locally
        old.sudo().write({'date_order': '2026-10-31 17:30:00'})
        self.env.flush_all()
        so = self._so(60, 4000)
        self._assert_blocked(so.action_confirm)
        self.assertEqual(self._rules(so), ['forecast'])
