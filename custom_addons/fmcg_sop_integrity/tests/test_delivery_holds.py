from odoo.exceptions import AccessError

from .common import FmcgCommon


class TestDeliveryHolds(FmcgCommon):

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

    def test_internal_transfer_to_customer_held(self):
        picking = self._delivery(
            self.customer_mt, self._lot(10),
            picking_type=self.env.ref('stock.picking_type_internal'))
        self.assertEqual(self._blocked_rules(picking), {'shelf_life'})

    def test_stock_user_cannot_release_credit(self):
        picking = self._delivery(self.customer_mt, self._lot(60))
        with self.assertRaises(AccessError):
            picking.with_user(self.stock_user).write({'fmcg_credit_released': True})
        with self.assertRaises(AccessError):
            self.env['stock.picking'].with_user(self.stock_user).create({
                'picking_type_id': self.picking_type_out.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.customers.id,
                'fmcg_credit_released': True})
        self.assertFalse(picking.fmcg_credit_released)
