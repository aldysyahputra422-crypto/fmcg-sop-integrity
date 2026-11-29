from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from .common import FmcgCommon

OLD_DAY = datetime(2001, 1, 15, 12, 0)


@tagged('post_install', '-at_install')
class TestCopilot(FmcgCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.copilot = cls.env['fmcg.sop.copilot']
        cls.rp = cls.env['fmcg.sop.exception']._fmcg_rp

    def _so(self, price=100000, cost=95000, qty=1):
        return self.env['sale.order'].create({
            'partner_id': self.customer_mt.id,
            'order_line': [(0, 0, {
                'product_id': self.product_uht.id, 'product_uom_qty': qty,
                'price_unit': price, 'purchase_price': cost})],
        })

    def _row(self, rule, record, old=False, **vals):
        row = self.env['fmcg.sop.exception'].sudo().create({
            'rule': rule, 'res_model': record._name, 'res_id': record.id,
            'partner_id': self.customer_mt.id, **vals})
        if old:  # tests only: the ORM does not let create_date be written
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE fmcg_sop_exception SET create_date=%s WHERE id=%s", (OLD_DAY, row.id))
            self.env.invalidate_all()
        return row

    def _check_shape(self, res, intent):
        self.assertEqual(res['intent'], intent)
        self.assertIsInstance(res['answer'], str)
        self.assertNotIn('<', res['answer'])
        self.assertLessEqual(len(res['links']), 5)
        for link in res['links']:
            self.assertEqual(set(link), {'label', 'model', 'ids'})
            self.assertTrue(link['ids'])

    def _link(self, res, model):
        return next((l for l in res['links'] if l['model'] == model), None)

    def test_held_summary_agrees_with_cockpit(self):
        so = self._so()
        self._row('margin', so, amount_at_block=so._fmcg_margin_gap_amount())
        res = self.copilot.ask("Berapa total margin & piutang yang ditahan?")
        self._check_shape(res, 'held_summary')
        b = self.env['fmcg.sop.exception']._cockpit_bounds('month')
        money = self.env['fmcg.sop.exception']._cockpit_money(b['from'], b['to'])
        self.assertGreater(money['margin_gap']['value'], 0)
        self.assertIn(self.rp(money['total']), res['answer'])
        for key in ('margin_gap', 'forecast_excess', 'credit_held', 'shelf_life_avoided'):
            self.assertIn(self.rp(money[key]['value']), res['answer'])
        open_rows = self.env['fmcg.sop.exception'].sudo().search_count(
            [('state', 'in', ('blocked', 'requested'))])
        self.assertIn(str(open_rows), res['answer'])
        self.assertTrue(self._link(res, 'sale.order'))

    def test_near_expiry(self):
        lot = self._lot(2)
        lot.name = 'CPLOT-NEAR'
        far = self._lot(200)
        far.name = 'CPLOT-FAR'
        res = self.copilot.ask("Batch mana yang hampir expired?")
        self._check_shape(res, 'near_expiry')
        self.assertIn('CPLOT-NEAR', res['answer'])
        self.assertIn('UHT Milk 1L', res['answer'])
        self.assertIn('hari lagi', res['answer'])
        self.assertNotIn('CPLOT-FAR', res['answer'])
        self.assertEqual(self._link(res, 'stock.lot')['ids'][0], lot.id)

    def test_late_vendors(self):
        slow = self.env['product.product'].create({
            'name': 'Slow Item', 'type': 'consu', 'is_storable': True})
        slow_seller = self.env['product.supplierinfo'].create({
            'partner_id': self.vendor.id, 'product_tmpl_id': slow.product_tmpl_id.id,
            'price': 1, 'delay': 1})
        for days in (498.0, 500.0, 502.0):  # real sync path: delay follows the mean
            slow_seller._fmcg_register_lead_time(days)
        for days in (490.0, 492.0):
            self.seller._fmcg_register_lead_time(days)
        res = self.copilot.ask("Vendor mana lead time-nya paling lama?")
        self._check_shape(res, 'late_vendors')
        self.assertNotIn('vs janji', res['answer'])
        self.assertIn("Vendor dengan lead time terlama:", res['answer'])
        self.assertIn("Dairy Vendor — Slow Item: rata-rata 500.0 hari (σ 2.0), 3 penerimaan",
                      res['answer'])
        self.assertLess(res['answer'].index('Slow Item'), res['answer'].index('UHT Milk 1L'))
        ids = self._link(res, 'product.supplierinfo')['ids']
        self.assertLess(ids.index(slow_seller.id), ids.index(self.seller.id))

    def test_keyword_routing(self):
        for text, intent in (
                ("Pelanggan mana yang telat bayar?", 'overdue_customers'),
                ("Vendor mana lead time-nya paling lama?", 'late_vendors'),
                ("Vendor mana paling sering telat?", 'late_vendors'),
                ("Berapa modal kerja yang tertahan di stok?", 'working_capital'),
                ("Kredit tertahan berapa?", 'held_summary'),
                ("Barang kadaluwarsa apa saja?", 'near_expiry')):
            self.assertEqual(self.copilot.ask(text)['intent'], intent, text)

    def test_near_expiry_orders_upcoming_first(self):
        gone = self._lot(-3)
        gone.name = 'CPLOT-GONE'
        soon = self._lot(10)
        soon.name = 'CPLOT-SOON'
        today = self._lot(0)
        today.expiration_date = fields.Datetime.now() - timedelta(hours=12)
        today.name = 'CPLOT-TODAY'
        res = self.copilot.ask("Batch mana yang hampir expired?")
        answer = res['answer']
        self.assertRegex(answer.split('\n')[0], r'^\d+ batch akan kedaluwarsa ≤30 hari, \d+ sudah lewat$')
        self.assertLess(answer.index('CPLOT-SOON'), answer.index('CPLOT-GONE'))
        self.assertIn('lewat 3 hari', answer)
        self.assertRegex(answer, r'CPLOT-TODAY — .* — kedaluwarsa hari ini')

    def test_labels_not_raw_keys(self):
        so = self._so()
        self._row('zero_cost', so, state='requested')
        audit = self.copilot.ask("Audit %s" % so.name)['answer']
        self.assertIn('Zero Cost (Approval Requested)', audit)
        self.assertNotIn('zero_cost', audit)
        self.assertNotIn('(requested)', audit)
        pending = self.copilot.ask("approval menunggu")['answer']
        self.assertIn('Zero Cost', pending)
        self.assertNotIn('zero_cost', pending)

    def test_handler_error_falls_back(self):
        with patch.object(self.registry['fmcg.sop.copilot'], '_answer_near_expiry',
                          side_effect=ValueError("boom")), mute_logger(
                              'odoo.addons.fmcg_sop_integrity.models.sop_copilot'):
            res = self.copilot.ask("Batch mana yang hampir expired?")
        self.assertEqual(res['intent'], 'error')
        self.assertTrue(res['answer'].startswith("Belum bisa menjawab itu."))

    def test_overdue_customers(self):
        self._invoice(self.customer_mt, 900000000000, -60)
        res = self.copilot.ask("Siapa saja yang piutangnya overdue?")
        self._check_shape(res, 'overdue_customers')
        self.assertIn('Modern Trade Customer', res['answer'])
        self.assertIn(self.rp(900000000000), res['answer'])
        self.assertIn(self.customer_mt.id, self._link(res, 'res.partner')['ids'])

    def test_pending_approvals(self):
        so = self._so()
        row = self._row('margin', so, old=True, state='requested')
        res = self.copilot.ask("Ada approval yang menunggu?")
        self._check_shape(res, 'pending_approvals')
        self.assertIn(row.name, res['answer'])
        self.assertEqual(self._link(res, 'fmcg.sop.exception')['ids'][0], row.id)

    def test_safety_alerts(self):
        customer = self.env['res.partner'].create({'name': 'Clean Customer'})
        product = self.env['product.product'].create({
            'name': 'Sugar 1kg', 'type': 'consu', 'is_storable': True,
            'uom_id': self.uom_unit.id, 'uom_po_id': self.uom_unit.id})
        seller = self.env['product.supplierinfo'].create({
            'partner_id': self.vendor.id, 'product_tmpl_id': product.product_tmpl_id.id,
            'price': 100, 'delay': 7})
        for days in (5.0, 7.0, 9.0):
            seller._fmcg_register_lead_time(days)
        self.env['stock.quant']._update_available_quantity(
            product, self.stock_location, 40)
        for days_ago in range(0, 84, 4):
            picking = self.env['stock.picking'].create({
                'picking_type_id': self.picking_type_out.id, 'partner_id': customer.id,
                'location_id': self.stock_location.id, 'location_dest_id': self.customers.id,
                'move_ids': [(0, 0, {
                    'name': product.name, 'product_id': product.id, 'product_uom_qty': 10,
                    'product_uom': self.uom_unit.id, 'location_id': self.stock_location.id,
                    'location_dest_id': self.customers.id})]})
            picking.action_confirm()
            picking.action_assign()
            picking.move_ids.write({'quantity': 10, 'picked': True})
            picking.button_validate()
            picking.move_ids.write({'date': fields.Datetime.now() - timedelta(days=days_ago)})
        self.env.flush_all()
        self.env.invalidate_all()
        tmpl = product.product_tmpl_id
        self.assertTrue(tmpl.fmcg_stock_alert)
        res = self.copilot.ask("Stok apa yang perlu restock?")
        self._check_shape(res, 'safety_alerts')
        self.assertIn('Sugar 1kg', res['answer'])
        self.assertIn(tmpl.id, self._link(res, 'product.template')['ids'])

    def test_working_capital(self):
        self._invoice(self.customer_mt, 700000, -60)
        res = self.copilot.ask("Berapa modal kerja yang berisiko?")
        self._check_shape(res, 'working_capital')
        b = self.env['fmcg.sop.exception']._cockpit_bounds('month')
        money = self.env['fmcg.sop.exception']._cockpit_money(b['from'], b['to'])
        wc = money['wc_at_risk']
        self.assertIn(self.rp(wc['value']), res['answer'])
        self.assertIn(self.rp(wc['overdue']['value']), res['answer'])
        self.assertIn(self.rp(wc['near_expiry']['value']), res['answer'])

    def test_audit_sale_order(self):
        so = self._so()
        row = self._row('margin', so, measured_value=0.05, threshold=0.08)
        res = self.copilot.ask("tolong audit order %s ya" % so.name.lower())
        self._check_shape(res, 'audit_document')
        self.assertIn(so.name, res['answer'])
        self.assertIn('Margin (Blocked)', res['answer'])
        self.assertIn('5.0%', res['answer'])
        self.assertEqual(self._link(res, 'sale.order')['ids'], [so.id])
        self.assertEqual(self._link(res, 'fmcg.sop.exception')['ids'], [row.id])

    def test_audit_picking(self):
        picking = self._delivery(self.customer_mt, self._lot(100))
        row = self._row('credit', picking, state='requested')
        res = self.copilot.ask("Audit %s" % picking.name)
        self._check_shape(res, 'audit_document')
        self.assertIn(picking.name, res['answer'])
        self.assertIn('Credit Limit (Approval Requested)', res['answer'])
        self.assertEqual(self._link(res, 'stock.picking')['ids'], [picking.id])
        self.assertEqual(self._link(res, 'fmcg.sop.exception')['ids'], [row.id])

    def test_help_and_fallback(self):
        helped = self.copilot.ask("Apa yang bisa kamu jawab?")
        self._check_shape(helped, 'help')
        lost = self.copilot.ask("cuaca besok bagaimana")
        self._check_shape(lost, 'fallback')
        self.assertTrue(lost['answer'].startswith("Belum bisa menjawab itu."))
        self.assertIn(helped['answer'], lost['answer'])
        self.assertEqual(self.copilot.ask('')['intent'], 'fallback')

    def test_quick_asks(self):
        so = self._so()
        self._row('margin', so)
        asks = self.copilot.quick_asks()
        self.assertEqual(len(asks), 4)
        self.assertEqual(asks[0], "Berapa margin & piutang yang ditahan bulan ini?")
        for text, intent in zip(asks, ('held_summary', 'near_expiry', 'late_vendors',
                                       'audit_document')):
            self.assertEqual(self.copilot.ask(text)['intent'], intent)
        self.assertEqual(asks[3], "Audit order %s" % so.name)
        self.assertEqual(asks[2], "Vendor mana lead time-nya paling lama?")

    def test_quick_asks_without_open_row(self):
        self.env['fmcg.sop.exception'].sudo().search([]).write({'state': 'approved'})
        self.assertEqual(self.copilot.quick_asks()[3], "Apa yang bisa kamu jawab?")

    def test_unknown_order_and_injection_text(self):
        res = self.copilot.ask("Audit order S99999")
        self.assertEqual(res['intent'], 'audit_document')
        self.assertIn("Dokumen S99999 tidak ditemukan.", res['answer'])
        res = self.copilot.ask("'; DROP TABLE sale_order;--")
        self.assertEqual(res['intent'], 'fallback')
        self.assertTrue(self.env['sale.order'].search_count([]) >= 0)

    def test_runs_as_user(self):
        so = self._so()
        so.user_id = self.salesman
        self._row('margin', so)
        self._lot(5)  # a near-expiry lot, so the batch answer reads stock.lot records
        copilot = self.copilot.with_user(self.salesman)
        for text in ("Berapa margin & piutang yang ditahan?", "Batch mana yang hampir expired?",
                     "Vendor mana lead time-nya paling lama?", "Audit order %s" % so.name,
                     "piutang overdue", "approval menunggu", "stok restock",
                     "modal kerja", "bantuan", "halo"):
            res = copilot.ask(text)
            self.assertTrue(res['answer'], text)
            self.assertNotEqual(res['intent'], 'error', text)  # a handler error is a failure
        self.assertIn(so.name, copilot.ask("Audit order %s" % so.name)['answer'])
        self.assertEqual(len(copilot.quick_asks()), 4)

    def test_audit_respects_record_rules(self):
        # a salesman with "own documents only" cannot audit another rep's order
        other_rep = self._create_user('fmcg_salesman2', ['sales_team.group_sale_salesman'])
        theirs = self._so()
        theirs.user_id = other_rep
        mine = self._so()
        mine.user_id = self.salesman
        self._row('margin', theirs, measured_value=0.05, threshold=0.08)
        copilot = self.copilot.with_user(self.salesman)
        res = copilot.ask("Audit order %s" % theirs.name)
        self.assertEqual(res['intent'], 'audit_document')
        self.assertIn("Dokumen %s tidak ditemukan." % theirs.name, res['answer'])
        self.assertNotIn('Margin', res['answer'])
        self.assertEqual(res['links'], [])
        res = copilot.ask("Audit order %s" % mine.name)
        self.assertIn("%s — status" % mine.name, res['answer'])
        # a stock user audits a delivery under his own (stock) rights
        picking = self._delivery(self.customer_mt, self._lot(100))
        stock_copilot = self.copilot.with_user(self.stock_user)
        self.assertIn("%s — status" % picking.name,
                      stock_copilot.ask("Audit %s" % picking.name)['answer'])
