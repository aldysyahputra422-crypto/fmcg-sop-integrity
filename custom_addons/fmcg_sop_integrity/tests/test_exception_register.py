from odoo.tests.common import tagged

from .common import FmcgCommon


@tagged('post_install', '-at_install')
class TestExceptionRegister(FmcgCommon):

    def _failure(self):
        return {'rule': 'margin', 'message': 'Margin 5.00% < 8.00%', 'measured_value': 0.05,
                'threshold': 0.08, 'partner_id': self.customer_mt.id, 'product_id': False}

    def _so(self):
        return self.env['sale.order'].create({'partner_id': self.customer_mt.id})

    def test_block_is_logged_and_raised(self):
        so = self._so()
        msg = self._assert_blocked(
            lambda: self.env['fmcg.sop.exception']._log_and_raise(so, [self._failure()]))
        self.assertIn('Margin 5.00%', msg)
        row = self._exceptions(so)
        self.assertEqual((len(row), row.rule, row.state, row.attempt_count),
                         (1, 'margin', 'blocked', 1))
        self.assertTrue(row.name.startswith('SOP/'))

    def test_repeat_block_increments_attempts(self):
        so = self._so()
        for _i in range(2):
            self._assert_blocked(
                lambda: self.env['fmcg.sop.exception']._log_and_raise(so, [self._failure()]))
        row = self._exceptions(so)
        self.assertEqual((len(row), row.attempt_count), (1, 2))

    def test_empty_failures_is_noop(self):
        so = self._so()
        self.assertIsNone(self.env['fmcg.sop.exception']._log_and_raise(so, []))
        self.assertFalse(self._exceptions(so))

    def test_rejected_row_not_reused(self):
        so = self._so()
        self._assert_blocked(
            lambda: self.env['fmcg.sop.exception']._log_and_raise(so, [self._failure()]))
        self._exceptions(so).sudo().write({'state': 'rejected'})
        self.env.flush_all()  # the register logs on another cursor: push the write to the DB
        self._assert_blocked(
            lambda: self.env['fmcg.sop.exception']._log_and_raise(so, [self._failure()]))
        rows = self._exceptions(so)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].state, 'blocked')  # _order id desc: newest first

    def test_same_rule_two_products_two_rows(self):
        so = self._so()
        product2 = self.env['product.product'].create({'name': 'UHT Milk 200ml'})
        failures = [
            {'rule': 'zero_cost', 'message': 'Zero cost %s' % p.name, 'measured_value': 0.0,
             'threshold': 0.0, 'partner_id': self.customer_mt.id, 'product_id': p.id}
            for p in (self.product_uht, product2)]
        for expected in (1, 2):
            self._assert_blocked(
                lambda: self.env['fmcg.sop.exception']._log_and_raise(so, failures))
            rows = self._exceptions(so)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows.mapped('attempt_count'), [expected, expected])
            self.assertEqual(set(rows.product_id.ids), {self.product_uht.id, product2.id})
