from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import tagged

from .common import FmcgCommon

OLD_FROM = datetime(2001, 1, 1)
OLD_TO = datetime(2001, 2, 1)
OLD_DAY = datetime(2001, 1, 15, 12, 0)


@tagged('post_install', '-at_install')
class TestCockpit(FmcgCommon):

    def _so(self, price=100000, cost=95000, qty=1):
        return self.env['sale.order'].create({
            'partner_id': self.customer_mt.id,
            'order_line': [(0, 0, {
                'product_id': self.product_uht.id, 'product_uom_qty': qty,
                'price_unit': price, 'purchase_price': cost})],
        })

    def _row(self, rule, record, old=True, **vals):
        row = self.env['fmcg.sop.exception'].sudo().create({
            'rule': rule, 'res_model': record._name, 'res_id': record.id,
            'partner_id': self.customer_mt.id, **vals})
        if old:  # tests only: the ORM does not let create_date be written
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE fmcg_sop_exception SET create_date=%s WHERE id=%s", (OLD_DAY, row.id))
            self.env.invalidate_all()
        return row

    def _money(self):
        return self.env['fmcg.sop.exception']._cockpit_money(OLD_FROM, OLD_TO)

    def test_rp_format(self):
        rp = self.env['fmcg.sop.exception']._fmcg_rp
        self.assertEqual(rp(0), 'Rp 0')
        self.assertEqual(rp(1234567.89), 'Rp 1.234.568')
        self.assertEqual(rp(-5000), '-Rp 5.000')

    def test_margin_gap_value(self):
        so = self._so(price=100000, cost=95000)
        self.assertAlmostEqual(so.margin, 5000)
        self._row('margin', so)
        self._row('zero_cost', so)  # same order again: counted once
        part = self._money()['margin_gap']
        self.assertAlmostEqual(part['value'], 3000)
        self.assertEqual((part['model'], part['ids']), ('sale.order', [so.id]))

    def test_forecast_excess_value(self):
        so = self._so()
        self._row('forecast', so, product_id=self.product_uht.id,
                  measured_value=160, threshold=150)
        part = self._money()['forecast_excess']
        self.assertAlmostEqual(part['value'], 30000)
        self.assertEqual((part['model'], part['ids']), ('sale.order', [so.id]))

    def test_credit_held_and_shelf_life(self):
        so = self._so(price=5000, qty=2)
        held = self._delivery(self.customer_mt, self._lot(100), qty=2)
        held.move_ids.write({'sale_line_id': so.order_line.id})
        held_cost = self._delivery(self.customer_mt, self._lot(100), qty=2)
        released = self._delivery(self.customer_mt, self._lot(100), qty=2)
        self._row('overdue', held)
        self._row('credit', held_cost, state='requested')
        self._row('credit', released, state='approved')  # no longer held
        credit = self._money()['credit_held']
        self.assertAlmostEqual(credit['value'], 2 * 5000 + 2 * 3000)  # SO price / cost fallback
        self.assertEqual(sorted(credit['ids']), sorted((held | held_cost).ids))
        self.assertEqual(credit['model'], 'stock.picking')

        short = self._delivery(self.customer_mt, self._lot(5), qty=2)    # SLA is 30 days
        fine = self._delivery(self.customer_mt, self._lot(100), qty=2)
        self._row('shelf_life', short, state='rejected')  # any state counts
        self._row('shelf_life', fine)
        shelf = self._money()['shelf_life_avoided']
        self.assertAlmostEqual(shelf['value'], 2 * 3000)
        self.assertIn(short.id, shelf['ids'])
        self.assertEqual(shelf['model'], 'stock.picking')

    def test_total_and_period_filter(self):
        so = self._so()
        self._row('margin', so)                                  # 3,000
        self._row('forecast', so, product_id=self.product_uht.id,
                  measured_value=160, threshold=150)             # 30,000
        picking = self._delivery(self.customer_mt, self._lot(100), qty=1)
        self._row('overdue', picking)                            # 3,000 at cost
        self._row('forecast', so, old=False, product_id=self.product_uht.id,
                  measured_value=999, threshold=0)               # created now: outside
        money = self._money()
        self.assertAlmostEqual(money['total'], 3000 + 30000 + 3000)
        self.assertAlmostEqual(money['total'], sum(
            money[k]['value'] for k in
            ('margin_gap', 'forecast_excess', 'credit_held', 'shelf_life_avoided')))
        recent = self.env['fmcg.sop.exception']._cockpit_money(
            datetime(2002, 1, 1), datetime(2002, 2, 1))
        self.assertEqual(recent['total'], 0)

    def test_wc_at_risk(self):
        before = self._money()['wc_at_risk']
        self._invoice(self.customer_mt, 10000, -30)
        self._lot(5)  # 10 on hand at 3,000 cost
        after = self._money()['wc_at_risk']
        self.assertAlmostEqual(after['overdue']['value'] - before['overdue']['value'], 10000)
        self.assertAlmostEqual(
            after['near_expiry']['value'] - before['near_expiry']['value'], 30000)
        self.assertEqual(after['overdue']['model'], 'res.partner')
        self.assertIn(self.customer_mt.id, after['overdue']['ids'])
        self.assertEqual(after['near_expiry']['model'], 'stock.lot')
        self.assertAlmostEqual(after['value'], after['overdue']['value'] + after['near_expiry']['value'])

    def test_blocked_delivery_flows_into_cockpit(self):
        self._invoice(self.customer_mt, 10000, -30)
        picking = self._delivery(self.customer_mt, self._lot(100), qty=2)
        self._assert_blocked(picking.button_validate)
        self.env.invalidate_all()
        now = fields.Datetime.now()
        credit = self.env['fmcg.sop.exception']._cockpit_money(
            now - timedelta(days=1), now + timedelta(days=1))['credit_held']
        self.assertIn(picking.id, credit['ids'])
        self.assertGreaterEqual(credit['value'], 2 * 3000)

    def test_cockpit_data_shape(self):
        data = self.env['fmcg.sop.exception'].cockpit_data('month')
        self.assertEqual(set(data), {
            'period', 'kpis', 'money', 'cards', 'approvals', 'calendar', 'funnel',
            'trend', 'can_apply_reorder'})
        self.assertEqual(set(data['period']), {'from', 'to', 'label'})
        self.assertEqual(set(data['kpis']), {'protected', 'blocked', 'awaiting', 'wc_at_risk'})
        self.assertEqual(set(data['kpis']['protected']), {'value', 'prev', 'delta_pct'})
        self.assertEqual([c['key'] for c in data['cards']],
                         ['margin', 'shelf_life', 'credit', 'forecast', 'safety', 'approvals'])
        for card in data['cards']:
            self.assertEqual(
                set(card), {'key', 'title', 'value', 'display', 'caption', 'model', 'ids', 'avatars'})
            self.assertLessEqual(len(card['avatars']), 4)
        self.assertEqual([c['model'] for c in data['cards']], [
            'sale.order', 'stock.picking', 'stock.picking', 'sale.order',
            'product.template', 'fmcg.sop.exception'])
        self.assertEqual([f['stage'] for f in data['funnel']], [
            'quotations', 'margin_cleared', 'credit_cleared', 'delivered'])
        self.assertEqual(len(data['trend']), 6)
        self.assertEqual(set(data['trend'][-1]['counts']),
                         {'margin', 'zero_cost', 'forecast', 'overdue', 'credit', 'shelf_life'})
        self.assertEqual(data['trend'][-1]['month'], fields.Date.today().strftime('%Y-%m'))
        self.assertRegex(data['calendar']['month'], r'^\d{4}-\d{2}$')
        self.assertIsInstance(data['can_apply_reorder'], bool)
        self.assertEqual(data['cards'][0]['display'][:2], 'Rp')
        self.assertEqual(len(self.env['fmcg.sop.exception'].cockpit_data('30d')['trend']), 6)

    def test_cockpit_data_content(self):
        # an expiring lot and an incoming receipt this month show on the calendar,
        # a requested row shows in the approvals queue and the awaiting KPI
        lot = self._lot(0)
        so = self._so()
        row = self._row('margin', so, old=False, state='requested')
        data = self.env['fmcg.sop.exception'].cockpit_data('month')
        day = fields.Datetime.context_timestamp(
            self.env.user, lot.expiration_date).strftime('%Y-%m-%d')
        if day[:7] == data['calendar']['month']:  # skip on the last minutes of a month
            self.assertIn(lot.id, data['calendar']['days'][day]['expiries'])
        self.assertIn(row.id, data['kpis']['awaiting']['ids'])
        approvals = data['cards'][5]
        self.assertGreaterEqual(approvals['value'], 1)
        self.assertIn('MT', approvals['avatars'])  # "Modern Trade Customer"
        self.assertLessEqual(len(data['approvals']), 5)

    def test_cockpit_data_empty_period(self):
        bounds = {'from': OLD_FROM, 'to': OLD_TO, 'prev_from': datetime(2000, 12, 1),
                  'prev_to': OLD_FROM, 'label': 'Test'}
        with patch.object(type(self.env['fmcg.sop.exception']), '_cockpit_bounds',
                          return_value=bounds):
            data = self.env['fmcg.sop.exception'].cockpit_data('month')
        self.assertEqual(data['kpis']['protected'], {'value': 0, 'prev': 0, 'delta_pct': None})
        self.assertEqual(data['kpis']['blocked'], {'value': 0, 'prev': 0, 'delta_pct': None})
        self.assertEqual(data['money']['total'], 0)
        self.assertEqual([f['count'] for f in data['funnel']], [0, 0, 0, 0])

    def test_cockpit_data_as_salesman(self):
        data = self.env['fmcg.sop.exception'].with_user(self.salesman).cockpit_data('month')
        self.assertEqual(len(data['cards']), 6)
        self.assertFalse(data['can_apply_reorder'])
        stock_manager = self._create_user('fmcg_stock_mgr', ['stock.group_stock_manager'])
        data = self.env['fmcg.sop.exception'].with_user(stock_manager).cockpit_data('month')
        self.assertTrue(data['can_apply_reorder'])
