import math
import statistics
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import FmcgCommon


@tagged('post_install', '-at_install')
class TestSafetyStock(FmcgCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A customer without invoices, so no credit/overdue hold interferes.
        cls.customer_clean = cls.env['res.partner'].create({'name': 'Clean Customer'})

    def _product(self, name='Sugar 1kg', onhand=0.0, with_seller=True):
        product = self.env['product.product'].create({
            'name': name,
            'type': 'consu',
            'is_storable': True,
            'tracking': 'none',
            'uom_id': self.uom_unit.id,
            'uom_po_id': self.uom_unit.id,
        })
        seller = self.env['product.supplierinfo']
        if with_seller:
            seller = self.env['product.supplierinfo'].create({
                'partner_id': self.vendor.id,
                'product_tmpl_id': product.product_tmpl_id.id,
                'price': 100,
                'delay': 7,
            })
        if onhand:
            self.env['stock.quant']._update_available_quantity(
                product, self.stock_location, onhand)
        return product, seller

    def _ship(self, product, qty, days_ago):
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_out.id,
            'partner_id': self.customer_clean.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.customers.id,
            'move_ids': [(0, 0, {
                'name': product.name,
                'product_id': product.id,
                'product_uom_qty': qty,
                'product_uom': self.uom_unit.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customers.id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        picking.move_ids.write({'quantity': qty, 'picked': True})
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        picking.move_ids.write({'date': fields.Datetime.now() - timedelta(days=days_ago)})
        self.env.flush_all()

    def _measured_seller(self, seller):
        for days in (5.0, 7.0, 9.0):  # mean 7, sample variance 4
            seller._fmcg_register_lead_time(days)

    def test_safety_stock_formula(self):
        product, seller = self._product(onhand=1000)
        self._measured_seller(seller)
        shipped = {days_ago: 10 for days_ago in range(0, 84, 4)}  # 21 days of 10
        for days_ago, qty in shipped.items():
            self._ship(product, qty, days_ago)
        # zero-filled 84-day series built from the same data
        series = [shipped.get(days_ago, 0) for days_ago in range(84)]
        mean = statistics.mean(series)
        std = statistics.stdev(series)
        lead, lead_std = 7.0, 2.0
        expected_ss = 1.65 * math.sqrt(lead * std ** 2 + mean ** 2 * lead_std ** 2)
        expected_rop = mean * lead + expected_ss

        tmpl = product.product_tmpl_id
        self.assertAlmostEqual(tmpl.fmcg_daily_demand, mean, places=2)
        self.assertAlmostEqual(tmpl.fmcg_demand_std, std, places=2)
        self.assertAlmostEqual(tmpl.fmcg_lead_time_days, lead, places=2)
        self.assertAlmostEqual(tmpl.fmcg_lead_time_std, lead_std, places=2)
        self.assertAlmostEqual(tmpl.fmcg_safety_stock, expected_ss, places=2)
        self.assertAlmostEqual(tmpl.fmcg_reorder_point, expected_rop, places=2)

    def test_uses_delay_when_no_samples(self):
        product, seller = self._product()
        seller.delay = 5
        self._ship_stock_for(product)
        tmpl = product.product_tmpl_id
        self.assertEqual(seller.fmcg_delivery_count, 0)
        self.assertAlmostEqual(tmpl.fmcg_lead_time_days, 5.0)
        self.assertAlmostEqual(tmpl.fmcg_lead_time_std, 0.0)
        self.assertGreater(tmpl.fmcg_safety_stock, 0)

    def _ship_stock_for(self, product):
        self.env['stock.quant']._update_available_quantity(
            product, self.stock_location, 100)
        for days_ago in (1, 3, 5):
            self._ship(product, 10, days_ago)

    def test_no_vendor_no_demand(self):
        product, __ = self._product(with_seller=False)
        tmpl = product.product_tmpl_id
        self.assertEqual(tmpl.fmcg_daily_demand, 0.0)
        self.assertEqual(tmpl.fmcg_demand_std, 0.0)
        self.assertEqual(tmpl.fmcg_lead_time_days, 0.0)
        self.assertEqual(tmpl.fmcg_safety_stock, 0.0)
        self.assertEqual(tmpl.fmcg_reorder_point, 0.0)
        self.assertFalse(tmpl.fmcg_stock_alert)

    def test_stock_alert_and_search(self):
        product, seller = self._product(onhand=40)
        self._measured_seller(seller)
        for days_ago in range(0, 84, 4):
            self._ship(product, 10, days_ago)
        tmpl = product.product_tmpl_id
        tmpl.invalidate_recordset()
        self.assertLess(tmpl.qty_available, tmpl.fmcg_reorder_point)
        self.assertTrue(tmpl.fmcg_stock_alert)
        found = self.env['product.template'].search([('fmcg_stock_alert', '=', True)])
        self.assertIn(tmpl, found)
        # plenty of stock: no alert, not found
        self.env['stock.quant']._update_available_quantity(
            product, self.stock_location, 5000)
        self.env.invalidate_all()
        self.assertFalse(tmpl.fmcg_stock_alert)
        found = self.env['product.template'].search([('fmcg_stock_alert', '=', True)])
        self.assertNotIn(tmpl, found)

    def test_z_from_config_parameter(self):
        product, seller = self._product(onhand=1000)
        self._measured_seller(seller)
        for days_ago in range(0, 84, 4):
            self._ship(product, 10, days_ago)
        tmpl = product.product_tmpl_id
        base = tmpl.fmcg_safety_stock
        self.assertGreater(base, 0)
        self.env['ir.config_parameter'].sudo().set_param('fmcg_sop_integrity.service_level_z', '2.33')
        tmpl.invalidate_recordset()
        self.assertAlmostEqual(tmpl.fmcg_safety_stock, base * 2.33 / 1.65, places=2)

    def test_apply_reorder_rule(self):
        product, seller = self._product(onhand=1000)
        self._measured_seller(seller)
        for days_ago in range(0, 84, 4):
            self._ship(product, 10, days_ago)
        tmpl = product.product_tmpl_id
        rop = tmpl.fmcg_reorder_point
        manager = self._create_user('fmcg_stock_manager', ['stock.group_stock_manager'])
        self.assertTrue(tmpl.with_user(manager).action_fmcg_apply_reorder_rule())
        warehouse = self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1)
        rule = self.env['stock.warehouse.orderpoint'].search([
            ('product_id', '=', product.id), ('warehouse_id', '=', warehouse.id)])
        self.assertEqual(len(rule), 1)
        self.assertEqual(rule.product_min_qty, math.ceil(rop))
        self.assertGreaterEqual(rule.product_max_qty, math.ceil(rop))
        # second run updates, never duplicates; a bigger existing max is kept
        rule.product_max_qty = math.ceil(rop) + 500
        tmpl.with_user(manager).action_fmcg_apply_reorder_rule()
        self.assertEqual(len(rule.search([('product_id', '=', product.id)])), 1)
        self.assertEqual(rule.product_max_qty, math.ceil(rop) + 500)
        with self.assertRaises(AccessError):
            tmpl.with_user(self.salesman).action_fmcg_apply_reorder_rule()

    def test_demand_ignores_other_company(self):
        product, __ = self._product(onhand=1000)
        for days_ago in range(0, 84, 4):
            self._ship(product, 10, days_ago)
        tmpl = product.product_tmpl_id
        before = tmpl._fmcg_demand_stats()
        self.assertGreater(before[0], 0)
        other = self.env['res.company'].create({'name': 'Other Co'})
        self.env['stock.move'].search([('product_id', '=', product.id)]).sudo().write(
            {'company_id': other.id})
        self.env.flush_all()
        self.assertEqual(tmpl._fmcg_demand_stats(), (0.0, 0.0))

    def test_apply_reactivates_archived_rule(self):
        product, seller = self._product(onhand=1000)
        self._measured_seller(seller)
        for days_ago in range(0, 84, 4):
            self._ship(product, 10, days_ago)
        tmpl = product.product_tmpl_id
        manager = self._create_user('fmcg_stock_manager2', ['stock.group_stock_manager'])
        tmpl.with_user(manager).action_fmcg_apply_reorder_rule()
        Orderpoint = self.env['stock.warehouse.orderpoint'].with_context(active_test=False)
        rule = Orderpoint.search([('product_id', '=', product.id)])
        rule.write({'active': False, 'product_min_qty': 0, 'product_max_qty': 0})
        tmpl.with_user(manager).action_fmcg_apply_reorder_rule()
        rules = Orderpoint.search([('product_id', '=', product.id)])
        self.assertEqual(rules, rule)
        self.assertTrue(rule.active)
        self.assertEqual(rule.product_min_qty, math.ceil(tmpl.fmcg_reorder_point))

    def test_apply_refuses_without_reorder_point(self):
        # no vendor: ROP 0. A hand-tuned rule must not be rewritten to a minimum of 0.
        product, __ = self._product(onhand=10, with_seller=False)
        tmpl = product.product_tmpl_id
        self.assertEqual(tmpl.fmcg_reorder_point, 0.0)
        warehouse = self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1)
        rule = self.env['stock.warehouse.orderpoint'].create({
            'product_id': product.id, 'warehouse_id': warehouse.id,
            'location_id': warehouse.lot_stock_id.id,
            'product_min_qty': 50, 'product_max_qty': 80})
        manager = self._create_user('fmcg_stock_manager3', ['stock.group_stock_manager'])
        with self.assertRaises(UserError):
            tmpl.with_user(manager).action_fmcg_apply_reorder_rule()
        self.assertEqual((rule.product_min_qty, rule.product_max_qty), (50, 80))
