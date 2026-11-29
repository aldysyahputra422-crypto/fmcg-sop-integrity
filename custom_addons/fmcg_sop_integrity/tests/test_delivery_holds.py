from datetime import timedelta

from odoo import fields

from .common import FmcgCommon


class TestDeliveryHolds(FmcgCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.stock_location = cls.env.ref('stock.stock_location_stock')
        cls.customers = cls.env.ref('stock.stock_location_customers')
        cls.suppliers = cls.env.ref('stock.stock_location_suppliers')
        cls.picking_type_out = cls.env.ref('stock.picking_type_out')
        cls.lot_seq = 0

    def _today(self):
        return fields.Date.context_today(self.env['res.partner'])

    def _invoice(self, partner, amount, due_days):
        inv = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'invoice_date': self._today(),
            'invoice_date_due': self._today() + timedelta(days=due_days),
            'invoice_line_ids': [(0, 0, {
                'name': 'Goods', 'quantity': 1, 'price_unit': amount,
            })],
        })
        inv.action_post()
        return inv

    def _lot(self, days):
        self.lot_seq += 1
        lot = self.env['stock.lot'].create({
            'name': 'L%03d' % self.lot_seq,
            'product_id': self.product_uht.id,
            'company_id': self.env.company.id,
            'expiration_date': fields.Datetime.now() + timedelta(days=days) if days is not None else False,
        })
        self.env['stock.quant']._update_available_quantity(
            self.product_uht, self.stock_location, 10, lot_id=lot)
        return lot

    def _delivery(self, partner, lot, qty=1, dest=None):
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.picking_type_out.id,
            'partner_id': partner.id,
            'location_id': self.stock_location.id,
            'location_dest_id': (dest or self.customers).id,
            'move_ids': [(0, 0, {
                'name': self.product_uht.name,
                'product_id': self.product_uht.id,
                'product_uom_qty': qty,
                'product_uom': self.uom_unit.id,
                'location_id': self.stock_location.id,
                'location_dest_id': (dest or self.customers).id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        picking.move_line_ids.write({'lot_id': lot.id, 'quantity': qty, 'picked': True})
        self.env.flush_all()
        return picking

    def _validate(self, picking):
        return picking.with_user(self.stock_user).button_validate()

    def _blocked_rules(self, picking):
        self._assert_blocked(lambda: self._validate(picking))
        return set(self._exceptions(picking).mapped('rule'))

    def test_overdue_blocked(self):
        self._invoice(self.customer_mt, 1000, -20)
        picking = self._delivery(self.customer_mt, self._lot(60))
        self.assertEqual(self._blocked_rules(picking), {'overdue'})
        row = self._exceptions(picking)
        self.assertEqual(row.measured_value, 20)
        self.assertEqual(row.threshold, 14)
        self.assertEqual(row.partner_id, self.customer_mt)

    def test_overdue_within_tolerance_passes(self):
        self._invoice(self.customer_mt, 1000, -10)
        picking = self._delivery(self.customer_mt, self._lot(60))
        self._validate(picking)
        self.assertEqual(picking.state, 'done')

    def test_partial_paid_overdue_blocked(self):
        inv = self._invoice(self.customer_mt, 1000, -20)
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=inv.ids,
        ).create({'amount': 500}).action_create_payments()
        self.assertEqual(inv.payment_state, 'partial')
        picking = self._delivery(self.customer_mt, self._lot(60))
        self.assertEqual(self._blocked_rules(picking), {'overdue'})

    def test_child_address_inherits_hold(self):
        self._invoice(self.customer_mt, 1000, -20)
        picking = self._delivery(self.customer_mt_branch, self._lot(60))
        self.assertEqual(self._blocked_rules(picking), {'overdue'})
        self.assertEqual(self._exceptions(picking).partner_id, self.customer_mt)

    def test_credit_limit_blocked(self):
        self.customer_mt.sudo().write({
            'use_partner_credit_limit': True, 'credit_limit': 1_000_000})
        self._invoice(self.customer_mt, 1_500_000, 30)
        picking = self._delivery(self.customer_mt, self._lot(60))
        self.assertEqual(self._blocked_rules(picking), {'credit'})
        row = self._exceptions(picking)
        self.assertEqual(row.measured_value, 1_500_000)
        self.assertEqual(row.threshold, 1_000_000)

    def test_shelf_life_short_blocked(self):
        picking = self._delivery(self.customer_mt, self._lot(10))
        self.assertEqual(self._blocked_rules(picking), {'shelf_life'})
        row = self._exceptions(picking)
        self.assertEqual(row.measured_value, 10)
        self.assertEqual(row.threshold, 30)
        self.assertEqual(row.product_id, self.product_uht)

    def test_shelf_life_ok_passes(self):
        picking = self._delivery(self.customer_mt, self._lot(40))
        self._validate(picking)
        self.assertEqual(picking.state, 'done')

    def test_lot_without_expiry_blocked(self):
        picking = self._delivery(self.customer_mt, self._lot(None))
        self.assertEqual(self._blocked_rules(picking), {'shelf_life'})
        self.assertEqual(self._exceptions(picking).measured_value, 0)

    def test_vendor_return_not_held(self):
        self._invoice(self.vendor, 1000, -20)
        picking = self._delivery(self.vendor, self._lot(10), dest=self.suppliers)
        self._validate(picking)
        self.assertEqual(picking.state, 'done')

    def test_credit_released_skips_credit_rules_only(self):
        self._invoice(self.customer_mt, 1000, -20)
        picking = self._delivery(self.customer_mt, self._lot(10))
        picking.fmcg_credit_released = True
        self.env.flush_all()
        self.assertEqual(self._blocked_rules(picking), {'shelf_life'})

    def test_overdue_amount_search(self):
        self._invoice(self.customer_mt, 1000, -20)
        found = self.env['res.partner'].search([('fmcg_overdue_amount', '>', 0)])
        self.assertIn(self.customer_mt, found)
        self.assertNotIn(self.vendor, found)
        self.assertEqual(self.customer_mt.fmcg_overdue_amount, 1000)

    def test_no_partner_delivery_skips_credit(self):
        picking = self._delivery(self.env['res.partner'], self._lot(40))
        self._validate(picking)
        self.assertEqual(picking.state, 'done')

    def test_no_partner_short_lot_blocked(self):
        picking = self._delivery(self.env['res.partner'], self._lot(10))
        self.assertEqual(self._blocked_rules(picking), {'shelf_life'})
        row = self._exceptions(picking)
        self.assertFalse(row.partner_id)
        self.assertEqual(row.threshold, 30)
