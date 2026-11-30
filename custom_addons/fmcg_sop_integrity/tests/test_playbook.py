from odoo.exceptions import AccessError
from odoo.tests.common import tagged

from ..models.sop_copilot import HELP_LINES
from .common import FmcgCommon


@tagged('post_install', '-at_install')
class TestPlaybook(FmcgCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Article = cls.env['fmcg.playbook.article']
        Article.search([]).unlink()
        cls.article = Article.create({
            'name': "Aturan margin", 'category': 'rule', 'rule': 'margin', 'body': '<p>8%</p>'})
        cls.copilot = cls.env['fmcg.sop.copilot']

    def test_rule_field_reuses_register_selection(self):
        Exc = self.env['fmcg.sop.exception']
        self.assertEqual(
            self.env['fmcg.playbook.article']._fields['rule'].selection,
            Exc._fields['rule'].selection)

    def test_salesman_reads_but_cannot_write(self):
        art = self.article.with_user(self.salesman)
        self.assertEqual(art.name, "Aturan margin")
        with self.assertRaises(AccessError):
            art.write({'name': 'x'})
        with self.assertRaises(AccessError):
            self.env['fmcg.playbook.article'].with_user(self.salesman).create({'name': 'y'})
        with self.assertRaises(AccessError):
            art.unlink()

    def test_stock_user_reads(self):
        self.assertEqual(self.article.with_user(self.stock_user).name, "Aturan margin")

    def test_managers_write(self):
        Article = self.env['fmcg.playbook.article']
        for user in (self.sale_manager, self.accountant):
            art = Article.with_user(user).create({'name': 'Baru %s' % user.login})
            art.write({'name': 'Ubah %s' % user.login})
            art.unlink()
        self.article.with_user(self.sale_manager).write({'sequence': 5})

    def test_article_body_sanitized(self):
        art = self.env['fmcg.playbook.article'].create({
            'name': 'XSS',
            'body': '<p>x</p><script>alert(1)</script><img src=x onerror=alert(1)>'})
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertIn('x', art.body)
        self.assertNotIn('script', art.body)
        self.assertNotIn('onerror', art.body)

    def test_smart_button_opens_rule_article(self):
        row = self.env['fmcg.sop.exception'].sudo().create({
            'rule': 'margin', 'res_model': 'sale.order', 'res_id': 1})
        self.assertEqual(row.playbook_count, 1)
        action = row.action_open_playbook()
        self.assertEqual(action['res_model'], 'fmcg.playbook.article')
        self.assertEqual(action['view_mode'], 'form')
        self.assertEqual(action['res_id'], self.article.id)
        other = self.env['fmcg.sop.exception'].sudo().create({
            'rule': 'credit', 'res_model': 'stock.picking', 'res_id': 1})
        self.assertEqual(other.playbook_count, 0)  # button hidden: no article for the rule

    def test_smart_button_lists_several_articles(self):
        self.env['fmcg.playbook.article'].create({'name': 'Margin FAQ', 'rule': 'margin'})
        row = self.env['fmcg.sop.exception'].sudo().create({
            'rule': 'margin', 'res_model': 'sale.order', 'res_id': 1})
        action = row.action_open_playbook()
        self.assertEqual(action['view_mode'], 'list,form')
        self.assertEqual(action['domain'], [('rule', '=', 'margin')])

    def test_copilot_playbook_intent(self):
        res = self.copilot.ask("Apa SOP approval?")
        self.assertEqual(res['intent'], 'playbook')
        self.assertNotIn('<', res['answer'])
        self.assertIn("Aturan margin", res['answer'])
        link = res['links'][0]
        self.assertEqual(link['model'], 'fmcg.playbook.article')
        self.assertEqual(link['ids'], [self.article.id])
        for text in ("Di mana panduan kredit?", "buka s&op playbook", "playbook"):
            self.assertEqual(self.copilot.ask(text)['intent'], 'playbook', text)
        # register names are not playbook questions
        self.assertNotEqual(self.copilot.ask("cek SOP/2026/0001")['intent'], 'playbook')

    def test_copilot_playbook_caps_names_at_five(self):
        for i in range(6):
            self.env['fmcg.playbook.article'].create({'name': 'Art %d' % i})
        res = self.copilot.ask("playbook")
        self.assertEqual(res['answer'].count("\n- "), 5)

    def test_help_ends_with_playbook_link(self):
        res = self.copilot.ask("Apa yang bisa kamu jawab?")
        self.assertEqual(res['intent'], 'help')
        self.assertEqual(res['links'][-1]['label'], "Lihat S&OP Playbook")
        self.assertEqual(res['links'][-1]['model'], 'fmcg.playbook.article')

    def test_existing_routing_unchanged(self):
        expected = {
            "Berapa margin & piutang yang ditahan bulan ini?": 'held_summary',
            "Batch mana yang hampir expired?": 'near_expiry',
            "Vendor mana lead time-nya paling lama?": 'late_vendors',
            "Apa yang bisa kamu jawab?": 'help',
            "Pelanggan mana yang piutangnya overdue?": 'overdue_customers',
            "Approval apa yang masih menunggu?": 'pending_approvals',
            "Produk mana yang di bawah safety stock?": 'safety_alerts',
            "Berapa modal kerja yang berisiko?": 'working_capital',
            "Audit order S00790 atau WH/OUT/00012": 'audit_document',
        }
        for text in self.copilot.quick_asks()[:3] + list(HELP_LINES):
            want = expected.get(text)
            if want:
                self.assertEqual(self.copilot.ask(text)['intent'], want, text)
        self.assertEqual(self.copilot.ask(self.copilot.quick_asks()[3])['intent'],
                         'audit_document')
        for text, want in expected.items():
            self.assertEqual(self.copilot.ask(text)['intent'], want, text)
        for text in HELP_LINES:
            self.assertNotEqual(self.copilot.ask(text)['intent'], 'playbook', text)
