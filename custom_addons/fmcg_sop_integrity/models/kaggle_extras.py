"""Generated (not from Kaggle) demo content for Project and Discuss, written after the Kaggle
replay so the figures quoted in Discuss are computed from the seeded records."""
from datetime import timedelta

from odoo import Command, api, fields, models

STAGES = [('Backlog', False), ('Dikerjakan', False), ('Review', False), ('Selesai', True)]
PROJECTS = [
    ('Peluncuran SKU Baru 2026', 'salesmgr', [
        ('Finalisasi harga & margin SKU baru (min. 8%)', 3, 'done'),
        ('Set forecast cap awal per distributor', 3, 'done'),
        ('Listing SKU baru di Modern Trade Jawa Timur', 2, 'progress'),
        ('Sampling produk ke 20 toko General Trade', 2, 'progress'),
        ('Evaluasi sell-through 4 minggu pertama', 1, 'backlog'),
        ('Review hasil peluncuran di rapat S&OP', 1, 'backlog'),
    ]),
    ('Ekspansi Distributor Jawa Barat', 'sales', [
        ('Survei 10 calon distributor Bandung & Bogor', 3, 'done'),
        ('Cek riwayat pembayaran & set credit limit', 3, 'done'),
        ('Negosiasi termin 30 hari', 2, 'review'),
        ('Onboarding di Odoo (customer, pricelist, SLA shelf-life)', 2, 'progress'),
        ('Order perdana & kunjungan pertama', 1, 'backlog'),
    ]),
    ('Audit FEFO Gudang Surabaya', 'admin', [
        ('Rekonsiliasi lot vs stok fisik', 3, 'done'),
        ('Tandai lot < 30 hari expiry', 3, 'review'),
        ('Uji aturan shelf-life hold pada pengiriman', 2, 'progress'),
        ('Laporan temuan ke Finance', 1, 'backlog'),
    ]),
    ('Program Promo Ramadan 2027', 'salesmgr', [
        ('Proyeksi demand Ramadan dari data 12 bulan', 3, 'progress'),
        ('Rencana stok & safety stock per SKU', 2, 'backlog'),
        ('Kesepakatan promo dengan Modern Trade', 2, 'backlog'),
        ('Monitoring margin promo mingguan', 1, 'backlog'),
    ]),
]
STAGE_OF = {'backlog': 0, 'progress': 1, 'review': 2, 'done': 3}


class FmcgKaggleExtras(models.AbstractModel):
    _name = 'fmcg.kaggle.extras'
    _description = 'FMCG generated Project and Discuss demo content'

    @api.model
    def _extras_users(self):
        ref = lambda x: self.env.ref('fmcg_sop_integrity.%s' % x, raise_if_not_found=False)
        admin = self.env.ref('base.user_admin')
        return {'sales': ref('demo_user_sales') or admin, 'salesmgr': ref('demo_user_sales_manager')
                or admin, 'finance': ref('demo_user_finance_manager') or admin, 'admin': admin}

    @api.model
    def _extras_projects(self):
        users = self._extras_users()
        Project = self.env['project.project'].with_context(tracking_disable=True)
        today = fields.Date.context_today(self)
        stages = self.env['project.task.type']
        for name, fold in STAGES:
            stages |= stages.search([('name', '=', name), ('user_id', '=', False)], limit=1) \
                or stages.create({'name': name, 'fold': fold})
        for p_index, (name, owner, tasks) in enumerate(PROJECTS):
            if Project.search([('name', '=', name)], limit=1):
                continue
            project = Project.create({'name': name, 'user_id': users[owner].id,
                                      'type_ids': [Command.set(stages.ids)]})
            for t_index, (task, priority, state) in enumerate(tasks):
                stage = stages[STAGE_OF[state]]
                deadline = today + timedelta(days=(t_index - 2) * 7 + p_index * 3)
                self.env['project.task'].with_context(tracking_disable=True).create({
                    'name': task, 'project_id': project.id, 'stage_id': stage.id,
                    'user_ids': [Command.set(users[owner].ids)],
                    'priority': '1' if priority == 3 else '0',
                    'date_deadline': deadline,
                    'state': '1_done' if state == 'done' else '01_in_progress',
                })

    @api.model
    def _extras_facts(self, products, customers):
        """Figures quoted in Discuss, from the seeded records."""
        Line = self.env['sale.order.line']
        start = fields.Date.context_today(self).replace(day=1)
        groups = Line._read_group(
            [('order_id.state', '=', 'sale'), ('order_id.date_order', '>=', start),
             ('product_id', 'in', [p.id for p in products.values()])],
            ['product_id'], ['product_uom_qty:sum'], order='product_uom_qty:sum desc', limit=1)
        top = groups[0] if groups else None
        overdue = sum(c.fmcg_overdue_amount for c in customers.values())
        late = [c.name for c in customers.values() if c.fmcg_overdue_amount > 0]
        receipts = self.env['stock.picking'].search_count(
            [('picking_type_code', '=', 'incoming'), ('state', '=', 'done'),
             ('partner_id', 'in', [c.id for c in self.env['res.partner'].search(
                 [('ref', '=like', 'KGL-V-%')])])])
        return {
            'top': top and top[0].display_name, 'top_qty': top and int(top[1]),
            'overdue': overdue, 'late': late, 'receipts': receipts,
            'customers': len(customers),
        }

    @api.model
    def _extras_discuss(self, products, customers):
        users = self._extras_users()
        f = self._extras_facts(products, customers)
        rp = lambda v: 'Rp {:,.0f}'.format(v).replace(',', '.')
        channels = [
            ('sop-mingguan', 'Rapat S&OP mingguan: forecast, stok, dan exception', [
                ('salesmgr', "Selamat pagi tim. Agenda minggu ini: review forecast bulan "
                             "berjalan, stok kritis, dan exception yang menunggu approval."),
                ('sales', "SKU paling laku bulan ini: %s (%s unit)." % (
                    f['top'] or '-', '{:,}'.format(f['top_qty'] or 0).replace(',', '.'))),
                ('finance', "Piutang jatuh tempo pelanggan distributor saat ini %s." %
                 rp(f['overdue'])),
                ('salesmgr', "Oke, pengiriman ke pelanggan yang telat bayar tetap ditahan "
                             "sistem sampai Finance approve di S&OP register."),
                ('admin', "Safety stock sudah dihitung ulang dari demand 12 minggu terakhir; "
                          "cek kartu Safety-stock alerts di Cockpit."),
            ]),
            ('sales-jawa-timur', 'Koordinasi tim sales Jawa Timur', [
                ('sales', "Kunjungan minggu ini: Surabaya, Malang, Sidoarjo. Fokus listing "
                          "SKU baru di Modern Trade."),
                ('salesmgr', "Jangan lupa: order di atas 1,5x forecast akan diblok otomatis, "
                             "ajukan override di register kalau memang ada promo."),
                ('sales', "Siap. %s pelanggan aktif sudah tercatat di Odoo." % f['customers']),
            ]),
            ('gudang-logistik', 'Gudang, penerimaan barang, dan FEFO', [
                ('admin', "%s penerimaan dari 5 vendor sudah divalidasi 12 bulan terakhir; "
                          "lead time aktual otomatis masuk ke data vendor." % f['receipts']),
                ('admin', "Lot yang mendekati expiry ditandai merah di S&OP Calendar."),
                ('finance', "Tagihan vendor bulan ini belum dibayar, jadwal bayar minggu "
                            "depan."),
            ]),
        ]
        Channel = self.env['discuss.channel']
        now = fields.Datetime.now()
        for c_index, (name, description, messages) in enumerate(channels):
            if Channel.search([('name', '=', name)], limit=1):
                continue
            channel = Channel.create({'name': name, 'description': description,
                                      'channel_type': 'channel'})
            channel.add_members(partner_ids=[u.partner_id.id for u in set(users.values())],
                                post_joined_message=False)
            for m_index, (who, body) in enumerate(messages):
                message = channel.with_user(users[who]).sudo().message_post(
                    body=body, message_type='comment', subtype_xmlid='mail.mt_comment')
                when = now - timedelta(days=len(messages) - m_index, hours=c_index * 2)
                self.env.cr.execute("UPDATE mail_message SET date=%s WHERE id=%s",
                                    (when, message.id))

    @api.model
    def _extras_seed(self, products, customers):
        self._extras_projects()
        self._extras_discuss(products, customers)

    # ------------------------------------------------------------------ inbox
    DIVISIONS = {
        'gudang': 'Andi Pratama (Gudang Surabaya)',
        'purchasing': 'Dewi Lestari (Purchasing)',
        'qa': 'Rizky Hidayat (Quality Assurance)',
        'marketing': 'Maya Sari (Trade Marketing)',
        'logistik': 'Fajar Nugroho (Logistik & Distribusi)',
    }

    @api.model
    def _extras_division_partners(self):
        """Division staff as contacts of the company (they write messages; no login)."""
        company = self.env.company.partner_id
        Partner = self.env['res.partner']
        out = {}
        for key, name in self.DIVISIONS.items():
            out[key] = Partner.search([('name', '=', name), ('parent_id', '=', company.id)],
                                      limit=1) or Partner.create({
                'name': name, 'parent_id': company.id, 'type': 'contact',
                'email': '%s@fmcg-demo.invalid' % key})
        return out

    @api.model
    def _extras_inbox_items(self):
        """(author key or user key, record, body) from the seeded records; missing records
        are skipped."""
        rp = lambda v: 'Rp {:,.0f}'.format(v).replace(',', '.')
        today = fields.Date.context_today(self)
        items = []
        held = self.env['stock.picking'].search(
            [('partner_id.ref', 'in', ('KGL-C-111', 'KGL-C-312')),
             ('picking_type_code', '=', 'outgoing'), ('state', 'not in', ('done', 'cancel'))],
            limit=1)
        if held:
            items.append(('gudang', held, "Pengiriman %s ke %s sudah siap di dock tapi tertahan "
                          "sistem (piutang jatuh tempo). Mohon Finance cek di S&OP register "
                          "sebelum truk berangkat jam 14.00." % (held.name, held.partner_id.name)))
        overdue = self.env['account.move'].search(
            [('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),
             ('payment_state', '=', 'not_paid'), ('invoice_date_due', '<', today)],
            order='invoice_date_due asc', limit=1)
        if overdue:
            items.append(('finance', overdue, "Invoice %s (%s) sudah lewat jatuh tempo %d hari, "
                          "sisa %s. Sales tolong follow up minggu ini." % (
                              overdue.name, overdue.partner_id.name,
                              (today - overdue.invoice_date_due).days,
                              rp(overdue.amount_residual))))
        po = self.env['purchase.order'].search(
            [('partner_id.ref', '=like', 'KGL-V-%'), ('state', '=', 'purchase')],
            order='date_approve desc', limit=1)
        if po:
            seller = po.order_line[:1].product_id.seller_ids[:1]
            items.append(('purchasing', po, "PO %s dari %s: lead time aktual vendor sekarang "
                          "%.1f hari (janji %d hari); safety stock dihitung ulang dari angka aktual ini." % (
                              po.name, po.partner_id.name, seller.fmcg_actual_lead_time,
                              seller.delay)))
        receipt = self.env['stock.picking'].search(
            [('picking_type_code', '=', 'incoming'), ('state', '=', 'done')],
            order='date_done desc', limit=1)
        if receipt:
            items.append(('logistik', receipt, "Penerimaan %s sudah divalidasi. Dua palet "
                          "ditaruh di rak transit dulu, putaway besok pagi." % receipt.name))
        yogurt = self.env['product.template'].search(
            [('default_code', '=like', 'YO-%')], order='default_code', limit=1)
        if yogurt:
            items.append(('qa', yogurt, "Hasil uji mikro batch terbaru %s lolos. Shelf life "
                          "minimal ke Modern Trade tetap 30 hari, mohon tetap FEFO." %
                          yogurt.display_name))
        task = self.env['project.task'].search(
            [('project_id.name', '=', 'Program Promo Ramadan 2027')], limit=1)
        if task:
            items.append(('marketing', task, "Draft mekanisme promo (beli 2 gratis 1) sudah "
                          "saya lampirkan konsepnya. Margin per SKU tolong dicek supaya tidak "
                          "di bawah 8%."))
        order = self.env['sale.order'].search(
            [('partner_id.ref', '=like', 'KGL-C-%'), ('state', '=', 'sale'),
             ('delivery_status', '!=', 'full')], order='date_order desc', limit=1)
        if order:
            items.append(('sales', order, "Order %s dari %s sudah confirm, customer minta "
                          "dikirim sebelum Jumat." % (order.name, order.partner_id.name)))
        row = self.env['fmcg.sop.exception'].search(
            [('state', 'in', ('blocked', 'requested'))], order='id desc', limit=1)
        if row:
            items.append(('finance', row, "Exception %s: saya review dulu riwayat bayarnya, "
                          "keputusan approve/reject hari ini." % row.name))
        return items

    @api.model
    def _extras_inbox(self):
        """Messages from other divisions on real records, addressed to the managers and admin
        so they land in their Discuss Inbox (needaction notifications)."""
        users = self._extras_users()
        # notifications are only kept in Odoo (Discuss Inbox) for "Handle in Odoo" users;
        # with "By email" they become outgoing mails and the Inbox stays empty
        self.env['res.users'].browse({u.id for u in users.values()}).sudo().write(
            {'notification_type': 'inbox'})
        divisions = self._extras_division_partners()
        recipients = list({u.partner_id.id for u in users.values()})
        now = fields.Datetime.now()
        items = self._extras_inbox_items()
        for n, (who, record, body) in enumerate(items):
            if who in divisions:
                author, poster = divisions[who], record.sudo()
            else:
                author, poster = users[who].partner_id, record.with_user(users[who]).sudo()
            message = poster.message_post(
                body=body, author_id=author.id, partner_ids=[
                    p for p in recipients if p != author.id],
                # internal note: reaches the named colleagues, never the record's
                # customer/vendor followers
                message_type='comment', subtype_xmlid='mail.mt_note')
            when = now - timedelta(hours=2 + 5 * (len(items) - n))
            self.env.cr.execute("UPDATE mail_message SET date=%s WHERE id=%s",
                                (when, message.id))
        return len(items)
