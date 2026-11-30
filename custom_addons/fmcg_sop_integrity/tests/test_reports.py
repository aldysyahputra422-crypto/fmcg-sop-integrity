import base64
import csv
import html
import io
import re
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests.common import tagged

from .common import FmcgCommon

REPORT = 'fmcg_sop_integrity.action_report_sop_executive'
HEADER = ['Reference', 'Rule', 'Document', 'Partner', 'Product', 'Amount at block',
          'State', 'Created', 'Requested by', 'Decided by']
EMPTY_BOUNDS = {'from': datetime(2001, 1, 1), 'to': datetime(2001, 2, 1),
                'prev_from': datetime(2000, 12, 1), 'prev_to': datetime(2001, 1, 1),
                'label': 'Test'}


@tagged('post_install', '-at_install')
class TestReports(FmcgCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plain = cls._create_user('fmcg_plain', [])

    def _so(self, partner=None):
        return self.env['sale.order'].create({
            'partner_id': (partner or self.customer_mt).id,
            'order_line': [(0, 0, {'product_id': self.product_uht.id, 'product_uom_qty': 1,
                                   'price_unit': 100000, 'purchase_price': 95000})],
        })

    def _row(self, so, partner=None, amount=4200, **vals):
        return self.env['fmcg.sop.exception'].sudo().create({
            'rule': 'margin', 'res_model': 'sale.order', 'res_id': so.id,
            'partner_id': (partner or self.customer_mt).id, 'amount_at_block': amount, **vals})

    def _html(self, user, period='month'):
        out, kind = self.env['ir.actions.report'].with_user(user)._render_qweb_html(
            REPORT, [], data={'period': period})
        self.assertEqual(kind, 'html')
        return html.unescape(out.decode())

    def _csv_rows(self, user, period='month'):
        action = self.env['fmcg.sop.exception'].with_user(user).action_cockpit_csv(period)
        self.assertEqual(action['type'], 'ir.actions.act_url')
        self.assertEqual(action['target'], 'self')
        att_id = int(re.match(r'/web/content/(\d+)\?download=true$', action['url']).group(1))
        att = self.env['ir.attachment'].with_user(user).browse(att_id)
        text = base64.b64decode(att.datas).decode('utf-8-sig')
        return att, list(csv.reader(io.StringIO(text, newline='')))

    def test_report_action(self):
        action = self.env['fmcg.sop.exception'].with_user(self.salesman).action_cockpit_pdf('30d')
        self.assertEqual(action['type'], 'ir.actions.report')
        self.assertEqual(action['report_type'], 'qweb-pdf')
        self.assertEqual(action['report_name'], 'fmcg_sop_integrity.report_sop_executive')
        self.assertEqual(action['data'], {'period': '30d'})
        report = self.env.ref(REPORT)
        self.assertEqual(report.model, 'fmcg.sop.exception')
        self.assertEqual(report.paperformat_id.format, 'A4')
        self.assertEqual(report.paperformat_id.orientation, 'Portrait')

    def test_report_html_content(self):
        self._row(self._so(), amount=4200)
        total = self.env['fmcg.sop.exception'].with_user(self.salesman).cockpit_data(
            'month')['money']['total']
        page = self._html(self.salesman)
        self.assertIn("S&OP Executive Report", page)
        self.assertIn(self.env['fmcg.sop.exception']._fmcg_rp(total), page)
        for label in ("Quotations", "Margin & forecast cleared", "Credit & SLA cleared",
                      "Delivered"):
            self.assertIn(label, page)
        self.assertIn("Modern Trade Customer", page)  # top open register rows

    def test_report_and_csv_empty_period(self):
        Exc = type(self.env['fmcg.sop.exception'])
        no_lots = self.env['stock.lot']
        no_sellers = self.env['product.supplierinfo']
        with patch.object(Exc, '_cockpit_bounds', return_value=EMPTY_BOUNDS), \
                patch.object(Exc, '_cockpit_near_expiry_lots', return_value=no_lots), \
                patch.object(Exc, '_cockpit_report_vendors', return_value=no_sellers):
            page = self._html(self.salesman)
            _att, rows = self._csv_rows(self.salesman)
        # top register, near-expiry lots and vendor lead times are empty
        self.assertEqual(page.count("Tidak ada data"), 3)
        self.assertEqual(rows, [HEADER])

    def test_csv_columns_and_attachment(self):
        so = self._so()
        self._row(so, amount=4200, product_id=self.product_uht.id, requested_by=self.salesman.id)
        att, rows = self._csv_rows(self.salesman)
        self.assertEqual(rows[0], HEADER)
        row = next(r for r in rows[1:] if so.name in r)
        self.assertEqual(row[1], 'Margin')
        self.assertEqual(row[2], so.name)
        self.assertEqual(row[3], 'Modern Trade Customer')
        self.assertEqual(row[4], self.product_uht.display_name)
        self.assertEqual(row[5], '4200.00')
        self.assertEqual(row[6], 'Blocked')
        self.assertEqual(row[8], self.salesman.name)
        self.assertEqual(att.mimetype, 'text/csv')
        self.assertEqual(att.res_model, 'fmcg.sop.exception')
        self.assertRegex(att.name, r'^sop-register-\d{4}-\d{2}\.csv$')

    def test_csv_escaping(self):
        weird = self.env['res.partner'].create({'name': 'Toko "A", B\nC'})
        self._row(self._so(weird), partner=weird)
        _att, rows = self._csv_rows(self.salesman)
        self.assertIn('Toko "A", B\nC', [r[3] for r in rows[1:]])
        self.assertTrue(all(len(r) == len(HEADER) for r in rows))

    def test_gate(self):
        Exc = self.env['fmcg.sop.exception'].with_user(self.plain)
        with self.assertRaises(AccessError):
            Exc.action_cockpit_pdf('month')
        with self.assertRaises(AccessError):
            Exc.action_cockpit_csv('month')
        with self.assertRaises(AccessError):
            self._html(self.plain)

    def test_csv_formula_injection(self):
        evil = self.env['res.partner'].create({'name': '=HYPERLINK("http://x","y")'})
        product = self.env['product.product'].create({'name': '+cmd', 'type': 'consu'})
        self._row(self._so(evil), partner=evil, amount=-500, product_id=product.id)
        _att, rows = self._csv_rows(self.salesman)
        row = next(r for r in rows[1:] if r[3].startswith("'="))
        self.assertEqual(row[3], '\'=HYPERLINK("http://x","y")')
        self.assertEqual(row[4], "'+cmd")
        self.assertEqual(row[5], '-500.00')

    def test_csv_single_attachment_per_user(self):
        domain = [('res_model', '=', 'fmcg.sop.exception'), ('res_id', '=', 0),
                  ('name', '=like', 'sop-register-%.csv')]
        Att = self.env['ir.attachment'].sudo()
        self._csv_rows(self.sale_manager)
        self._csv_rows(self.salesman)
        self._csv_rows(self.salesman)
        self.assertEqual(Att.search_count(domain + [('create_uid', '=', self.salesman.id)]), 1)
        self.assertEqual(Att.search_count(domain + [('create_uid', '=', self.sale_manager.id)]), 1)

    def test_csv_attachment_private(self):
        att, _rows = self._csv_rows(self.salesman)
        other = self.env['ir.attachment'].with_user(self.sale_manager).browse(att.id)
        with self.assertRaises(AccessError):
            other.datas
