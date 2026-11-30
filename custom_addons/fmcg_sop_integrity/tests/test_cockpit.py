from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError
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

    def _row(self, rule, record, old=True, when=OLD_DAY, **vals):
        row = self.env['fmcg.sop.exception'].sudo().create({
            'rule': rule, 'res_model': record._name, 'res_id': record.id,
            'partner_id': self.customer_mt.id, **vals})
        if old:  # tests only: the ORM does not let create_date be written
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE fmcg_sop_exception SET create_date=%s WHERE id=%s", (when, row.id))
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
        self._row('margin', so, amount_at_block=2500)
        self._row('zero_cost', so, amount_at_block=3000)  # same order again: latest row once
        part = self._money()['margin_gap']
        self.assertAlmostEqual(part['value'], 3000)
        self.assertEqual((part['model'], part['ids']), ('sale.order', [so.id]))

    def test_forecast_excess_value(self):
        so = self._so()
        self._row('forecast', so, product_id=self.product_uht.id,
                  measured_value=160, threshold=150, amount_at_block=30000)
        part = self._money()['forecast_excess']
        self.assertAlmostEqual(part['value'], 30000)
        self.assertEqual((part['model'], part['ids']), ('sale.order', [so.id]))

    def test_credit_held_and_shelf_life(self):
        so = self._so(price=5000, qty=2)
        held = self._delivery(self.customer_mt, self._lot(100), qty=2)
        held.move_ids.write({'sale_line_id': so.order_line.id})
        held_cost = self._delivery(self.customer_mt, self._lot(100), qty=2)
        released = self._delivery(self.customer_mt, self._lot(100), qty=2)
        self._row('overdue', held, amount_at_block=held._fmcg_held_value())
        self._row('credit', held_cost, state='requested',
                  amount_at_block=held_cost._fmcg_held_value())
        self._row('credit', released, state='approved',  # no longer held
                  amount_at_block=released._fmcg_held_value())
        credit = self._money()['credit_held']
        self.assertAlmostEqual(credit['value'], 2 * 5000 + 2 * 3000)  # SO price / cost fallback
        self.assertEqual(sorted(credit['ids']), sorted((held | held_cost).ids))
        self.assertEqual(credit['model'], 'stock.picking')

        short = self._delivery(self.customer_mt, self._lot(5), qty=2)    # SLA is 30 days
        fine = self._delivery(self.customer_mt, self._lot(100), qty=2)
        self._row('shelf_life', short, state='rejected',  # a rejected override still counts
                  product_id=self.product_uht.id, amount_at_block=2 * 3000)
        self._row('shelf_life', fine, product_id=self.product_uht.id)
        shelf = self._money()['shelf_life_avoided']
        self.assertAlmostEqual(shelf['value'], 2 * 3000)
        self.assertIn(short.id, shelf['ids'])
        self.assertEqual(shelf['model'], 'stock.picking')

    def test_total_and_period_filter(self):
        so = self._so()
        self._row('margin', so, amount_at_block=3000)
        self._row('forecast', so, product_id=self.product_uht.id,
                  measured_value=160, threshold=150, amount_at_block=30000)
        picking = self._delivery(self.customer_mt, self._lot(100), qty=1)
        self._row('overdue', picking, amount_at_block=3000)      # 3,000 at cost
        self._row('forecast', so, old=False, product_id=self.product_uht.id,
                  measured_value=999, threshold=0, amount_at_block=1e6)  # created now: outside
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

    def test_card_captions_singular_plural(self):
        Exc = self.env['fmcg.sop.exception']
        self.assertEqual(Exc._cockpit_caption(1, "%d order", "%d orders"), "1 order")
        self.assertEqual(Exc._cockpit_caption(2, "%d order", "%d orders"), "2 orders")
        self.assertEqual(Exc._cockpit_caption(0, "%d order", "%d orders"), "0 orders")
        one, two = self._so(), self._so()
        money = self._money()
        money['margin_gap'] = {'value': 1.0, 'model': 'sale.order', 'ids': one.ids}
        money['forecast_excess'] = {'value': 1.0, 'model': 'sale.order', 'ids': (one | two).ids}
        cards = {c['key']: c for c in Exc._cockpit_cards(money, Exc.browse())}
        self.assertEqual(cards['margin']['caption'], "1 order below the margin floor")
        self.assertEqual(cards['forecast']['caption'], "2 orders over the forecast cap")
        self.assertEqual(cards['approvals']['caption'], "0 overrides waiting")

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
        Exc = self.env['fmcg.sop.exception']
        self.assertEqual(data['trend'][-1]['month'],  # the user's month, not the UTC date
                         Exc._cockpit_local(fields.Datetime.now()).strftime('%Y-%m'))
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

    def _backdate(self, table, records, when=OLD_DAY):
        self.env.flush_all()
        self.env.cr.execute("UPDATE %s SET create_date=%%s WHERE id IN %%s" % table,
                            (when, tuple(records.ids)))
        self.env.invalidate_all()

    def _old_bounds(self, prev_from=datetime(2000, 12, 1)):
        return patch.object(
            type(self.env['fmcg.sop.exception']), '_cockpit_bounds',
            return_value={'from': OLD_FROM, 'to': OLD_TO, 'prev_from': prev_from,
                          'prev_to': OLD_FROM, 'label': 'Test'})

    def test_funnel_stages(self):
        a = self._so()
        b = self._so()
        self._row('margin', b, old=False)  # open row: not margin-cleared
        c = self._so(cost=50000)
        c.action_confirm()
        self._row('credit', c.picking_ids, old=False)  # open credit row on its picking
        d = self._so(cost=50000)
        lot = self._lot(100)  # stocked before the confirmation so the delivery reserves it
        d.action_confirm()
        delivery = d.picking_ids
        delivery.action_assign()
        delivery.move_line_ids.write({'lot_id': lot.id, 'quantity': 1, 'picked': True})
        delivery.button_validate()
        self.assertEqual(delivery.state, 'done')
        orders = a | b | c | d
        self._backdate('sale_order', orders)
        with self._old_bounds():
            funnel = {f['stage']: f for f in
                      self.env['fmcg.sop.exception'].cockpit_data('month')['funnel']}
        expected = {'quotations': orders, 'margin_cleared': a | c | d,
                    'credit_cleared': d, 'delivered': d}
        for stage, recs in expected.items():
            self.assertEqual(sorted(funnel[stage]['ids']), sorted(recs.ids), stage)
            self.assertEqual(funnel[stage]['count'], len(recs), stage)
            self.assertAlmostEqual(funnel[stage]['value'], sum(recs.mapped('amount_untaxed')), msg=stage)

    def test_margin_clamp(self):
        so = self._so(price=100000, cost=90000)  # 10% margin, above the 8% floor
        self.assertEqual(so._fmcg_margin_gap_amount(), 0)
        self._row('margin', so)
        part = self._money()['margin_gap']
        self.assertEqual(part['value'], 0)

    def _now_money(self):
        now = fields.Datetime.now()
        return self.env['fmcg.sop.exception']._cockpit_money(
            now - timedelta(days=1), now + timedelta(days=1))

    def test_amount_at_block_snapshot(self):
        # the guard values the block when it fires; re-pricing afterwards does not erase it
        so = self._so(price=100000, cost=95000)                 # gap 8,000 - 5,000
        self._assert_blocked(so.action_confirm)
        row = self._exceptions(so).filtered(lambda r: r.rule == 'margin')
        self.assertAlmostEqual(row.amount_at_block, 3000)
        so.order_line.price_unit = 98000                         # gap 7,840 - 3,000
        self._assert_blocked(so.action_confirm)
        row = self._exceptions(so).filtered(lambda r: r.rule == 'margin')
        self.assertEqual(row.attempt_count, 2)
        self.assertAlmostEqual(row.amount_at_block, 4840)       # latest attempt
        so.order_line.price_unit = 120000                        # now above the floor
        so.action_confirm()
        self.assertEqual(so.state, 'sale')
        part = self._now_money()['margin_gap']
        self.assertIn(so.id, part['ids'])
        self.assertAlmostEqual(part['value'] - self._value_without(part, so), 4840)
        # an approved override is a risk the business accepted: not counted as protected
        row.sudo().state = 'approved'
        self.assertNotIn(so.id, self._now_money()['margin_gap']['ids'])

    def _value_without(self, part, order):
        # rows of other tests' orders created today may also be in the window
        Exc = self.env['fmcg.sop.exception'].sudo()
        others = Exc.search([('res_model', '=', 'sale.order'), ('res_id', 'in', part['ids']),
                             ('res_id', '!=', order.id), ('rule', 'in', ('margin', 'zero_cost')),
                             ('state', '!=', 'approved')])
        return sum(Exc._cockpit_latest(others, lambda r: r.res_id).mapped('amount_at_block'))

    def test_guard_amounts(self):
        # forecast: units over 150% of the cap at cost; deliveries: value at block time
        so = self._so(price=100000, cost=50000, qty=160)        # cap 100 -> limit 150
        self._assert_blocked(so.action_confirm)
        row = self._exceptions(so).filtered(lambda r: r.rule == 'forecast')
        self.assertAlmostEqual(row.amount_at_block, 10 * 3000)
        self._invoice(self.customer_mt, 10000, -30)
        picking = self._delivery(self.customer_mt, self._lot(5), qty=2)  # overdue + short
        self._assert_blocked(picking.button_validate)
        rows = self._exceptions(picking)
        self.assertAlmostEqual(rows.filtered(lambda r: r.rule == 'overdue').amount_at_block,
                               2 * 3000)
        self.assertAlmostEqual(rows.filtered(lambda r: r.rule == 'shelf_life').amount_at_block,
                               2 * 3000)

    def test_held_value_skips_cancelled_moves(self):
        picking = self._delivery(self.customer_mt, self._lot(100), qty=2)
        extra = self.env['stock.move'].create({
            'name': 'extra', 'product_id': self.product_uht.id, 'product_uom_qty': 5,
            'product_uom': self.uom_unit.id, 'picking_id': picking.id,
            'location_id': self.stock_location.id, 'location_dest_id': self.customers.id})
        self.assertAlmostEqual(picking._fmcg_held_value(), 7 * 3000)
        extra._action_cancel()
        self.assertAlmostEqual(picking._fmcg_held_value(), 2 * 3000)

    def test_credit_held_live_state(self):
        # a held delivery that later went out (or was cancelled) is no longer "held"
        self._invoice(self.customer_mt, 10000, -30)
        delivered = self._delivery(self.customer_mt, self._lot(100), qty=2)
        cancelled = self._delivery(self.customer_mt, self._lot(100), qty=2)
        still = self._delivery(self.customer_mt, self._lot(100), qty=2)
        for picking in (delivered, cancelled, still):
            self._assert_blocked(picking.button_validate)
        self.env.invalidate_all()
        ids = self._now_money()['credit_held']['ids']
        self.assertTrue({delivered.id, cancelled.id, still.id} <= set(ids))
        delivered.sudo().fmcg_credit_released = True  # e.g. paid; the row stays open
        delivered.button_validate()
        self.assertEqual(delivered.state, 'done')
        cancelled.action_cancel()
        ids = self._now_money()['credit_held']['ids']
        self.assertIn(still.id, ids)
        self.assertNotIn(delivered.id, ids)
        self.assertNotIn(cancelled.id, ids)

    def test_funnel_live_state(self):
        # blocked for margin, re-priced, confirmed and delivered: the open row no longer
        # stops it at "Margin cleared"; a done delivery with an open hold row is not held
        so = self._so(price=100000, cost=95000)
        self._assert_blocked(so.action_confirm)
        so.order_line.price_unit = 120000
        lot = self._lot(100)
        so.action_confirm()
        delivery = so.picking_ids
        self._row('credit', delivery, old=False)  # open hold row, then released and delivered
        delivery.sudo().fmcg_credit_released = True
        delivery.action_assign()
        delivery.move_line_ids.write({'lot_id': lot.id, 'quantity': 1, 'picked': True})
        delivery.button_validate()
        self.assertEqual(delivery.state, 'done')
        self.assertTrue(self._exceptions(so).filtered(lambda r: r.state == 'blocked'))
        self._backdate('sale_order', so)
        with self._old_bounds():
            funnel = {f['stage']: f['ids'] for f in
                      self.env['fmcg.sop.exception'].cockpit_data('month')['funnel']}
        for stage in ('quotations', 'margin_cleared', 'credit_cleared', 'delivered'):
            self.assertIn(so.id, funnel[stage], stage)

    def test_sales_users_can_open_lots(self):
        # the calendar and near-expiry drill-downs open stock.lot records as the user
        lot = self._lot(3)
        data = self.env['fmcg.sop.exception'].with_user(self.salesman).cockpit_data('month')
        ids = set(data['money']['wc_at_risk']['near_expiry']['ids'])
        for day in data['calendar']['days'].values():
            ids.update(day['expiries'])
        self.assertIn(lot.id, ids)
        for user in (self.salesman, self.sale_manager, self.accountant):
            names = self.env['stock.lot'].with_user(user).browse(sorted(ids)).read(['name'])
            self.assertEqual(len(names), len(ids))

    def test_entry_points_need_a_cockpit_group(self):
        plain = self._create_user('fmcg_plain_user', [])
        with self.assertRaises(AccessError):
            self.env['fmcg.sop.exception'].with_user(plain).cockpit_data('month')
        with self.assertRaises(AccessError):
            self.env['fmcg.sop.copilot'].with_user(plain).ask("piutang overdue")
        with self.assertRaises(AccessError):
            self.env['fmcg.sop.copilot'].with_user(plain).quick_asks()
        for user in (self.salesman, self.stock_user, self.accountant):
            self.assertTrue(self.env['fmcg.sop.exception'].with_user(user).cockpit_data('month'))

    def test_period_edges(self):
        Exc = self.env['fmcg.sop.exception']
        at_from, at_to = self._so(), self._so()
        self._row('margin', at_from, when=OLD_FROM)
        self._row('margin', at_to, when=OLD_TO)
        part = self._money()['margin_gap']
        self.assertEqual(part['ids'], [at_from.id])  # `from` inclusive, `to` exclusive
        b30 = Exc._cockpit_bounds('30d')
        self.assertEqual(b30['to'] - b30['from'], timedelta(days=30))
        self.assertEqual(b30['prev_to'], b30['from'])
        self.assertEqual(b30['from'] - b30['prev_from'], timedelta(days=30))
        self.assertEqual(b30['label'], 'Last 30 days')
        bm = Exc._cockpit_bounds('month')
        self.assertEqual(bm['prev_to'], bm['from'])
        self.assertEqual(bm['from'] - bm['prev_from'], bm['to'] - bm['from'])
        self.assertEqual(Exc._cockpit_local(bm['from']).strftime('%d %H:%M'), '01 00:00')

    def test_delta_pct(self):
        so = self._so()
        for _i in range(2):
            self._row('margin', so, when=datetime(2000, 12, 10))
        for _i in range(3):
            self._row('margin', so)
        with self._old_bounds():
            blocked = self.env['fmcg.sop.exception'].cockpit_data('month')['kpis']['blocked']
        self.assertEqual(blocked, {'value': 3, 'prev': 2, 'delta_pct': 50.0})

    def test_calendar_receipts(self):
        # 18:30 UTC on the 15th is 01:30 on the 16th in Jakarta (UTC+7)
        jakarta = self._create_user('fmcg_jakarta', ['sales_team.group_sale_salesman'])
        jakarta.tz = 'Asia/Jakarta'
        # the cockpit month is Jakarta's: on the last evening of a month (UTC) it is already
        # the next month there
        today = self.env['fmcg.sop.exception'].with_user(jakarta)._cockpit_local(
            fields.Datetime.now())
        receipt = self.env['stock.picking'].create({
            'picking_type_id': self.env.ref('stock.picking_type_in').id,
            'location_id': self.suppliers.id, 'location_dest_id': self.stock_location.id,
            'scheduled_date': datetime(today.year, today.month, 15, 18, 30)})
        days = self.env['fmcg.sop.exception'].with_user(jakarta).cockpit_data('month')[
            'calendar']['days']
        self.assertIn(receipt.id, days['%d-%02d-16' % (today.year, today.month)]['receipts'])
        self.assertNotIn(receipt.id, days.get(
            '%d-%02d-15' % (today.year, today.month), {}).get('receipts', []))

    def test_trend_counts(self):
        Exc = self.env['fmcg.sop.exception']
        so = self._so()
        before = {t['month']: t['counts'] for t in Exc.cockpit_data('month')['trend']}
        this_month = Exc._cockpit_month_start() + timedelta(days=1)
        last_month = Exc._cockpit_month_start(-1) + timedelta(days=5)
        self._row('margin', so, when=this_month)
        self._row('margin', so, when=this_month)
        self._row('shelf_life', so, when=last_month)
        after = {t['month']: t['counts'] for t in Exc.cockpit_data('month')['trend']}
        months = sorted(after)
        cur, prev = months[-1], months[-2]
        self.assertEqual(after[cur]['margin'] - before[cur]['margin'], 2)
        self.assertEqual(after[cur]['shelf_life'] - before[cur]['shelf_life'], 0)
        self.assertEqual(after[prev]['shelf_life'] - before[prev]['shelf_life'], 1)
        self.assertEqual(after[prev]['margin'] - before[prev]['margin'], 0)

    def test_near_expiry_edge(self):
        inside, outside = self._lot(29), self._lot(31)
        ids = self._money()['wc_at_risk']['near_expiry']['ids']
        self.assertIn(inside.id, ids)
        self.assertNotIn(outside.id, ids)

    def test_calendar_month_param(self):
        # events 3 months ahead show only when that month is requested
        Exc = self.env['fmcg.sop.exception']
        start = Exc._cockpit_month_start(3) + timedelta(days=9, hours=5)  # the 10th, mid-morning
        lot = self._lot(0)
        lot.expiration_date = start
        receipt = self.env['stock.picking'].create({
            'picking_type_id': self.env.ref('stock.picking_type_in').id,
            'location_id': self.suppliers.id, 'location_dest_id': self.stock_location.id,
            'scheduled_date': start})
        month = Exc._cockpit_local(start).strftime('%Y-%m')
        cal = Exc.cockpit_data('month', month)['calendar']
        self.assertEqual(cal['month'], month)
        day = Exc._cockpit_local(start).strftime('%Y-%m-%d')
        self.assertIn(lot.id, cal['days'][day]['expiries'])
        self.assertIn(receipt.id, cal['days'][day]['receipts'])
        current = Exc.cockpit_data('month')['calendar']
        self.assertNotEqual(current['month'], month)
        self.assertNotIn(day, current['days'])
        # a malformed month falls back to the current one
        self.assertEqual(Exc.cockpit_data('month', 'nope')['calendar']['month'], current['month'])

    def test_demo_history_idempotent(self):
        Exc = self.env['fmcg.sop.exception']
        param = self.env['ir.config_parameter'].sudo()
        param.set_param('fmcg_sop_integrity.demo_history_done', '')
        param.set_param('fmcg_sop_integrity.demo_trend_done', '')
        steps = ['_demo_history_orders', '_demo_history_open_order', '_demo_history_incoming',
                 '_demo_history_stock_alert', '_demo_history_request_override',
                 '_demo_history_trend', '_fmcg_backfill_amounts']
        patches = [patch.object(type(Exc), name, autospec=True) for name in steps]
        mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        # no demo data in the test database: nothing runs and no marker is set
        with patch.object(type(Exc), '_demo_ref', return_value=self.env['res.partner']):
            self.assertFalse(Exc._demo_generate_history())
        self.assertFalse(param.get_param('fmcg_sop_integrity.demo_history_done'))
        # with the demo records present it runs once, then never again
        with patch.object(type(Exc), '_demo_ref', return_value=self.product_uht), \
                patch.object(type(Exc), '_demo_lot_qty', return_value=10 ** 6):
            self.assertTrue(Exc._demo_generate_history())
            self.assertFalse(Exc._demo_generate_history())
        for mock in mocks:
            self.assertEqual(mock.call_count, 1)
        self.assertTrue(param.get_param('fmcg_sop_integrity.demo_history_done'))
        self.assertTrue(param.get_param('fmcg_sop_integrity.demo_trend_done'))
        # a database generated before the trend history gets only the trend part
        param.set_param('fmcg_sop_integrity.demo_trend_done', '')
        with patch.object(type(Exc), '_demo_ref', return_value=self.product_uht), \
                patch.object(type(Exc), '_demo_lot_qty', return_value=10 ** 6):
            self.assertTrue(Exc._demo_generate_history())
        self.assertEqual([m.call_count for m in mocks], [1, 1, 1, 1, 1, 2, 2])

    def test_demo_history_trend(self):
        # runs the real guards on the demo records; skipped on a database without demo data
        Exc = self.env['fmcg.sop.exception']
        products = {key: Exc._demo_ref(key) for key in (
            'demo_product_uht', 'demo_product_yogurt', 'demo_product_icecream')}
        if not all(products.values()) or not Exc._demo_ref('demo_user_sales_manager'):
            self.skipTest("no demo data in this database")
        before = Exc.sudo().search([]).ids
        Exc._demo_history_trend(products)
        self.env.invalidate_all()
        rows = Exc.sudo().search([('id', 'not in', before)])
        self.assertEqual(len(rows), 11)
        self.assertEqual(set(rows.mapped('state')), {'rejected'})
        self.assertEqual(set(rows.mapped('rule')), {'margin', 'forecast'})
        self.assertTrue(all(r.amount_at_block > 0 for r in rows))
        sales = Exc._demo_ref('demo_user_sales')
        months = {Exc.with_user(sales)._cockpit_local(r.create_date).strftime('%Y-%m')
                  for r in rows}
        expected = {Exc.with_user(sales)._cockpit_local(
            Exc.with_user(sales)._cockpit_month_start(o) + timedelta(days=2)).strftime('%Y-%m')
            for o in range(-5, 0)}
        self.assertEqual(months, expected)
        orders = self.env['sale.order'].browse(rows.mapped('res_id'))
        self.assertEqual(set(orders.mapped('state')), {'draft'})
        for row in rows.filtered(lambda r: r.rule == 'forecast'):
            # the month total is the quotation alone, not this month's other orders
            order = orders.browse(row.res_id)
            self.assertEqual(row.measured_value, order.order_line.product_uom_qty)
        trend = Exc.with_user(sales).cockpit_data('month')['trend']
        self.assertTrue(all(sum(t['counts'].values()) for t in trend[:5]))
