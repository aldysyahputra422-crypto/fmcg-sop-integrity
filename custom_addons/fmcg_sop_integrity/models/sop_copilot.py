import re

from odoo import api, fields, models

from .sop_exception import OPEN_STATES

DOC_RE = re.compile(r'\b(S\d{3,}|WH/OUT/\d+)\b', re.IGNORECASE)
MAX_ITEMS = 5

# (intent, keywords) in matching order; keywords are matched as whole words/phrases
# against the lowercased, punctuation-stripped question.
INTENTS = (
    ('held_summary', ('ditahan', 'tahan', 'blokir', 'diblokir', 'hold', 'held', 'protected',
                      'terselamatkan', 'margin & piutang')),
    ('near_expiry', ('expired', 'kedaluwarsa', 'kadaluarsa', 'expiry', 'hampir habis masa',
                     'shelf')),
    ('late_vendors', ('vendor', 'supplier', 'pemasok', 'telat', 'terlambat', 'lead time')),
    ('overdue_customers', ('piutang', 'overdue', 'tunggakan', 'telat bayar', 'receivable')),
    ('pending_approvals', ('approval', 'persetujuan', 'menunggu', 'approve', 'pending')),
    ('safety_alerts', ('safety', 'stok aman', 'reorder', 'restock', 'stok')),
    ('working_capital', ('modal kerja', 'working capital', 'nwc', 'cash')),
    ('help', ('bantuan', 'help', 'bisa apa', 'apa yang bisa')),
)

HELP_LINES = (
    "Berapa margin & piutang yang ditahan bulan ini?",
    "Batch mana yang hampir expired?",
    "Vendor mana paling sering telat?",
    "Audit order S00790 atau WH/OUT/00012",
    "Pelanggan mana yang piutangnya overdue?",
    "Approval apa yang masih menunggu?",
    "Produk mana yang di bawah safety stock?",
    "Berapa modal kerja yang berisiko?",
)


def _normalize(text):
    return ' '.join(re.sub(r'[^\w\s]', ' ', (text or '').lower()).split())


KEYWORDS = tuple(
    (intent, tuple(re.compile(r'\b%s\b' % re.escape(_normalize(k))) for k in words))
    for intent, words in INTENTS)


class FmcgSopCopilot(models.AbstractModel):
    _name = 'fmcg.sop.copilot'
    _description = 'S&OP Copilot (rule-based)'

    # ---- entry points ----------------------------------------------------------------

    @api.model
    def ask(self, text):
        text = str(text or '')[:500]
        match = DOC_RE.search(text)
        if match:
            intent, handler = 'audit_document', lambda: self._audit_document(match.group(1))
        else:
            norm = _normalize(text)
            intent = next((i for i, pats in KEYWORDS if any(p.search(norm) for p in pats)),
                          'fallback')
            handler = getattr(self, '_answer_%s' % intent, None) or self._answer_fallback
        answer, links = handler()
        return {'intent': intent, 'answer': answer,
                'links': [l for l in links if l['ids']][:MAX_ITEMS]}

    @api.model
    def quick_asks(self):
        rows = self.env['fmcg.sop.exception'].sudo().search([
            ('state', 'in', OPEN_STATES), ('res_model', '=', 'sale.order')])
        order = self.env['sale.order'].sudo().search(
            [('id', 'in', rows.mapped('res_id'))], order='id desc', limit=1)
        return [
            "Berapa margin & piutang yang ditahan bulan ini?",
            "Batch mana yang hampir expired?",
            "Vendor mana paling sering telat?",
            "Audit order %s" % order.name if order else "Apa yang bisa kamu jawab?",
        ]

    # ---- helpers ---------------------------------------------------------------------

    @api.model
    def _rp(self, amount):
        return self.env['fmcg.sop.exception']._fmcg_rp(amount)

    @staticmethod
    def _link(label, model, records):
        return {'label': label, 'model': model, 'ids': records.ids}

    @api.model
    def _help_text(self):
        return "Saya bisa menjawab:\n" + "\n".join("- %s" % q for q in HELP_LINES)

    # ---- handlers: each returns (answer, links) --------------------------------------

    @api.model
    def _answer_help(self):
        return self._help_text(), []

    @api.model
    def _answer_fallback(self):
        return "Belum bisa menjawab itu.\n" + self._help_text(), []

    @api.model
    def _answer_held_summary(self):
        Exc = self.env['fmcg.sop.exception']
        b = Exc._cockpit_bounds('month')
        money = Exc._cockpit_money(b['from'], b['to'])
        open_rows = Exc.sudo().search_count([('state', 'in', OPEN_STATES)])
        parts = (
            ('margin_gap', "Selisih margin"), ('forecast_excess', "Kelebihan forecast"),
            ('credit_held', "Kredit tertahan"), ('shelf_life_avoided', "Shelf life dihindari"))
        lines = ["Terselamatkan %s: %s." % (b['label'], self._rp(money['total']))]
        lines += ["- %s: %s" % (label, self._rp(money[key]['value'])) for key, label in parts]
        lines.append("%d baris register masih terbuka." % open_rows)
        links = [self._link(label, money[key]['model'],
                            self.env[money[key]['model']].browse(money[key]['ids']))
                 for key, label in parts]
        return "\n".join(lines), links

    @api.model
    def _answer_near_expiry(self):
        lots = self.env['fmcg.sop.exception']._cockpit_near_expiry_lots().sorted(
            lambda l: (l.expiration_date, l.id))
        if not lots:
            return "Tidak ada batch yang kedaluwarsa dalam 30 hari.", []
        now = fields.Datetime.now()
        lines = ["%d batch kedaluwarsa dalam 30 hari:" % len(lots)]
        for lot in lots[:MAX_ITEMS]:
            days = (lot.expiration_date - now).days
            when = "%d hari lagi" % days if days >= 0 else "lewat %d hari" % -days
            lines.append("%s — %s — %s — %g" % (
                lot.name, lot.product_id.display_name, when, lot.product_qty))
        return "\n".join(lines), [self._link("Batch hampir expired", 'stock.lot', lots)]

    @api.model
    def _answer_late_vendors(self):
        sellers = self.env['product.supplierinfo'].sudo().search(
            [('fmcg_delivery_count', '>', 0)]).sorted(
            lambda s: (s.delay - s.fmcg_actual_lead_time, -s.fmcg_lead_time_variance))
        if not sellers:
            return "Belum ada lead time vendor yang terukur.", []
        lines = ["Vendor paling telat dari janji:"]
        for s in sellers[:MAX_ITEMS]:
            lines.append("%s — %s: aktual %.1f hari vs janji %d hari (σ %.1f)" % (
                s.partner_id.name, s.product_tmpl_id.name, s.fmcg_actual_lead_time, s.delay,
                s.fmcg_lead_time_variance ** 0.5))
        return "\n".join(lines), [self._link(
            "Vendor telat", 'product.supplierinfo', sellers[:MAX_ITEMS])]

    @api.model
    def _answer_overdue_customers(self):
        partners = self.env['res.partner'].sudo().search(
            [('fmcg_overdue_amount', '>', 0)]).sorted(
            lambda p: (-p.fmcg_overdue_amount, p.id))
        if not partners:
            return "Tidak ada piutang overdue.", []
        total = sum(partners.mapped('fmcg_overdue_amount'))
        lines = ["Piutang overdue %s dari %d pelanggan:" % (self._rp(total), len(partners))]
        lines += ["%s — %s" % (p.name, self._rp(p.fmcg_overdue_amount))
                  for p in partners[:MAX_ITEMS]]
        return "\n".join(lines), [self._link(
            "Pelanggan overdue", 'res.partner', partners[:MAX_ITEMS])]

    @api.model
    def _answer_pending_approvals(self):
        rows = self.env['fmcg.sop.exception'].sudo().search(
            [('state', '=', 'requested')], order='create_date, id')
        if not rows:
            return "Tidak ada approval yang menunggu.", []
        now = fields.Datetime.now()
        lines = ["%d approval menunggu (terlama dulu):" % len(rows)]
        lines += ["%s — %s — %s — %d hari" % (
            r.name, r.rule, r.partner_id.name or '-', (now - r.create_date).days)
            for r in rows[:MAX_ITEMS]]
        return "\n".join(lines), [self._link(
            "Approval menunggu", 'fmcg.sop.exception', rows[:MAX_ITEMS])]

    @api.model
    def _answer_safety_alerts(self):
        alerts = self.env['product.template'].sudo().search([('fmcg_stock_alert', '=', True)])
        if not alerts:
            return "Tidak ada produk di bawah reorder point.", []
        lines = ["%d produk di bawah reorder point:" % len(alerts)]
        lines += ["%s — stok %g, ROP %.1f, safety %.1f" % (
            t.name, t.qty_available, t.fmcg_reorder_point, t.fmcg_safety_stock)
            for t in alerts[:MAX_ITEMS]]
        return "\n".join(lines), [self._link("Produk perlu restock", 'product.template',
                                             alerts[:MAX_ITEMS])]

    @api.model
    def _answer_working_capital(self):
        Exc = self.env['fmcg.sop.exception']
        b = Exc._cockpit_bounds('month')
        wc = Exc._cockpit_money(b['from'], b['to'])['wc_at_risk']
        lines = ["Modal kerja berisiko: %s." % self._rp(wc['value']),
                 "- Piutang overdue: %s (%d pelanggan)" % (
                     self._rp(wc['overdue']['value']), len(wc['overdue']['ids'])),
                 "- Stok hampir expired: %s (%d batch)" % (
                     self._rp(wc['near_expiry']['value']), len(wc['near_expiry']['ids']))]
        links = [self._link("Pelanggan overdue", 'res.partner',
                            self.env['res.partner'].sudo().browse(wc['overdue']['ids'])),
                 self._link("Batch hampir expired", 'stock.lot',
                            self.env['stock.lot'].sudo().browse(wc['near_expiry']['ids']))]
        return "\n".join(lines), links

    @api.model
    def _audit_document(self, name):
        for model in ('sale.order', 'stock.picking'):
            doc = self.env[model].sudo().search([('name', '=ilike', name)], limit=1)
            if doc:
                break
        else:
            return "Dokumen %s tidak ditemukan." % name, []
        state = dict(doc._fields['state']._description_selection(self.env)).get(
            doc.state, doc.state)
        rows = self.env['fmcg.sop.exception'].sudo().search([
            ('res_model', '=', doc._name), ('res_id', '=', doc.id)])
        lines = ["%s — status %s" % (doc.name, state)]
        if doc._name == 'sale.order':
            lines.append("Margin %.1f%%" % (doc.margin_percent * 100))
        if not rows:
            lines.append("Tidak ada baris register.")
        for row in rows[:MAX_ITEMS]:
            lines.append("%s — %s (%s): terukur %.4g vs batas %.4g" % (
                'Terbuka' if row.state in OPEN_STATES else 'Selesai',
                row.rule, row.state, row.measured_value, row.threshold))
        return "\n".join(lines), [
            self._link(doc.name, doc._name, doc),
            self._link("Register %s" % doc.name, 'fmcg.sop.exception', rows[:MAX_ITEMS])]
