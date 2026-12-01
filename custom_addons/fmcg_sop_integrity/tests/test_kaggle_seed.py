import os

from odoo.tests import tagged

from odoo.addons.fmcg_sop_integrity.models.kaggle_extras import PROJECTS

from .common import FmcgCommon

FIXTURE = os.path.join(os.path.dirname(__file__), 'data', 'kaggle_fixture')


@tagged('post_install', '-at_install')
class TestKaggleSeed(FmcgCommon):

    def setUp(self):
        super().setUp()
        # behave as on a database that was never seeded (all of this is rolled back)
        self.env['ir.config_parameter'].sudo().search(
            [('key', 'like', 'fmcg_sop_integrity.kaggle_seed_%')]).unlink()
        self.env['res.partner'].search([('ref', '=like', 'KGL-%')]).write({'ref': False})
        self.env['product.template'].search(
            [('default_code', 'in', ('MI-006', 'YO-001'))]).write({'default_code': False})
        self.env['project.project'].search(
            [('name', 'in', [p[0] for p in PROJECTS])]).write({'name': 'old'})
        self.env['discuss.channel'].search(
            [('name', 'in', ('sop-mingguan', 'sales-jawa-timur', 'gudang-logistik'))]).write(
            {'name': 'old'})

    def _seed(self):
        return self.env['fmcg.kaggle.seed']._kaggle_seed(data_dir=FIXTURE)

    def test_aggregation(self):
        import importlib.util
        path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'tools',
                            'kaggle_prepare.py')
        if not os.path.exists(path):
            self.skipTest("tools/ not shipped")
        spec = importlib.util.spec_from_file_location('kaggle_prepare', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        base = {'sku': 'MI-006', 'brand': 'B', 'segment': 'S', 'category': 'Milk',
                'channel': 'Retail', 'region': 'PL-North', 'promotion_flag': '0'}
        rows = [dict(base, date='2024-03-01', units_sold='10', price_unit='2.0',
                     delivery_days='2'),
                dict(base, date='2024-03-02', units_sold='5', price_unit='4.0',
                     delivery_days='4', promotion_flag='1'),
                dict(base, date='2023-03-02', units_sold='99', price_unit='9.0',
                     delivery_days='9')]
        skus, monthly = mod.aggregate(rows)
        self.assertEqual(len(skus), 1)
        self.assertEqual(len(monthly), 1)
        row = monthly[0]
        self.assertEqual((row['month'], row['units'], row['price'], row['promo_share'],
                          row['lead_mean'], row['lead_std']), (3, 15, 3.0, 0.5, 3.0, 1.0))

    def test_seed_replays_through_odoo_flows(self):
        self._seed()
        milk = self.env['product.product'].search([('default_code', '=', 'MI-006')])
        self.assertTrue(milk.is_storable)
        self.assertEqual(milk.list_price, round((5.0 + 5.2) / 2 * 4000, -2))
        self.assertAlmostEqual(milk.standard_price, round(milk.list_price * 0.76, -1))
        self.assertGreater(milk.fmcg_forecast_cap, 0)

        vendors = self.env['res.partner'].search([('ref', '=like', 'KGL-V-%')])
        self.assertEqual(len(vendors), 5)
        customers = self.env['res.partner'].search([('ref', '=like', 'KGL-C-%')])
        self.assertEqual(len(customers), 27)

        pos = self.env['purchase.order'].search([('partner_id', 'in', vendors.ids)])
        self.assertEqual(len(pos), 4)  # 2 months x 2 vendors with demand
        self.assertTrue(all(p.picking_ids.state == 'done' for p in pos))
        bills = pos.invoice_ids
        self.assertEqual(set(bills.mapped('state')), {'posted'})
        self.assertEqual(len(bills.filtered(lambda b: b.payment_state in ('paid', 'in_payment'))), 2)

        # receipts measured the dataset's delivery days (Welford, 2 receipts)
        seller = milk.seller_ids[:1]
        self.assertEqual(seller.fmcg_delivery_count, 2)
        self.assertAlmostEqual(seller.fmcg_actual_lead_time, 3.5, delta=0.1)

        orders = self.env['sale.order'].search([('partner_id', 'in', customers.ids)])
        self.assertEqual(len(orders), 4)
        self.assertEqual(sum(orders.order_line.mapped('product_uom_qty')), 360)
        late = customers.filtered(lambda c: c.ref == 'KGL-C-111')
        late_invoices = orders.filtered(lambda o: o.partner_id == late).invoice_ids
        self.assertTrue(late_invoices)
        self.assertTrue(all(i.payment_state == 'not_paid' for i in late_invoices))
        # history lies in earlier months
        oldest = min(orders.mapped('date_order'))
        self.assertLess(oldest.replace(day=1).date(),
                        max(orders.mapped('date_order')).replace(day=1).date())
        # no guard was bypassed: nothing blocked on margin or forecast
        rows = self.env['fmcg.sop.exception'].search(
            [('rule', 'in', ('margin', 'zero_cost', 'forecast')),
             ('partner_id', 'in', customers.ids)])
        self.assertFalse(rows)

    def test_seed_is_idempotent_and_adds_projects_and_discuss(self):
        self._seed()
        counts = (self.env['sale.order'].search_count([]),
                  self.env['purchase.order'].search_count([]))
        self._seed()
        self.assertEqual(counts, (self.env['sale.order'].search_count([]),
                                  self.env['purchase.order'].search_count([])))
        projects = self.env['project.project'].search(
            [('name', 'in', ['Peluncuran SKU Baru 2026', 'Program Promo Ramadan 2027'])])
        self.assertEqual(len(projects), 2)
        self.assertEqual(self.env['project.task'].search_count([('project_id', 'in', projects.ids)]), 10)
        channel = self.env['discuss.channel'].search([('name', '=', 'sop-mingguan')])
        self.assertEqual(len(channel), 1)
        bodies = ' '.join(channel.message_ids.mapped('body'))
        self.assertIn('Rp', bodies)

    def test_inbox_messages_from_divisions(self):
        self._seed()
        admin = self.env.ref('base.user_admin')
        self.assertEqual(admin.notification_type, 'inbox')
        inbox = self.env['mail.message'].with_user(admin).search([('needaction', '=', True)])
        self.assertGreaterEqual(len(inbox), 4)
        authors = inbox.author_id.mapped('name')
        self.assertTrue(any('Purchasing' in a for a in authors), authors)
        # internal notes only: nothing is e-mailed to customers or vendors
        self.assertTrue(all(m.subtype_id == self.env.ref('mail.mt_note') for m in inbox))
        self.assertFalse(self.env['mail.mail'].search([('mail_message_id', 'in', inbox.ids)]))
