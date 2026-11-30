import base64
import csv
import io
from datetime import timedelta

from odoo import _, api, fields, models

from .sop_exception import OPEN_STATES

REPORT_NAME = 'fmcg_sop_integrity.report_sop_executive'
CSV_HEADER = ('Reference', 'Rule', 'Document', 'Partner', 'Product', 'Amount at block',
              'State', 'Created', 'Requested by', 'Decided by')
CSV_DANGEROUS = ('=', '+', '-', '@', '\t', '\r')
TOP_ROWS = 10
TOP_VENDORS = 5


class FmcgSopException(models.Model):
    _inherit = 'fmcg.sop.exception'

    # ---- data helpers shared by the PDF and the CSV --------------------------------------

    @api.model
    def _cockpit_report_vendors(self):
        """Top vendors by measured lead time (same ordering as the Copilot)."""
        sellers = self.env['product.supplierinfo'].sudo().search(
            [('fmcg_delivery_count', '>', 0)]).sorted(
            lambda s: (-s.fmcg_actual_lead_time, -s.fmcg_lead_time_variance, s.id))
        return sellers[:TOP_VENDORS]

    @api.model
    def _csv_safe(self, value):
        """Neutralise spreadsheet formulas: text starting with = + - @ TAB CR gets a quote."""
        value = value or ''
        return "'" + value if value.startswith(CSV_DANGEROUS) else value

    @api.model
    def _cockpit_document_name(self, row):
        if row.res_model in self.env and row.res_id:
            record = self.env[row.res_model].sudo().browse(row.res_id).exists()
            if record:
                return record.display_name or ''
        return ''

    @api.model
    def _cockpit_selection_label(self, row, fname):
        return dict(row._fields[fname]._description_selection(self.env)).get(row[fname], '')

    @api.model
    def _cockpit_register_rows(self, bounds, open_only=False):
        domain = [('create_date', '>=', bounds['from']), ('create_date', '<', bounds['to'])]
        if open_only:
            return self.sudo().search(
                domain + [('state', 'in', OPEN_STATES)],
                order='amount_at_block desc, id desc', limit=TOP_ROWS)
        return self.sudo().search(domain, order='id desc')

    # ---- PDF -------------------------------------------------------------------------------

    @api.model
    def action_cockpit_pdf(self, period='month'):
        self._cockpit_check_user()
        return self.env.ref('fmcg_sop_integrity.action_report_sop_executive').report_action(
            None, data={'period': period})

    # ---- CSV -------------------------------------------------------------------------------

    @api.model
    def action_cockpit_csv(self, period='month'):
        """Register rows created in the period as a UTF-8 (BOM, for Excel) CSV download.

        The attachment has res_id 0, so Odoo only lets its creator read it. It is created
        through sudo(), which keeps the requesting user as create_uid, so exactly the user
        who asked can download it and nobody else can."""
        self._cockpit_check_user()
        bounds = self._cockpit_bounds(period)
        out = io.StringIO(newline='')
        writer = csv.writer(out, lineterminator='\r\n')
        writer.writerow(CSV_HEADER)
        for row in self._cockpit_register_rows(bounds):
            safe = self._csv_safe
            writer.writerow([
                safe(row.name),
                safe(self._cockpit_selection_label(row, 'rule')),
                safe(self._cockpit_document_name(row)),
                safe(row.partner_id.name),
                safe(row.product_id.display_name),
                '%.2f' % row.amount_at_block,
                safe(self._cockpit_selection_label(row, 'state')),
                self._cockpit_local(row.create_date).strftime('%Y-%m-%d %H:%M'),
                safe(row.requested_by.name),
                safe(row.approved_by.name),
            ])
        month = self._cockpit_local(bounds['to'] - timedelta(seconds=1)).strftime('%Y-%m')
        Attachment = self.env['ir.attachment'].sudo()
        Attachment.search([
            ('res_model', '=', 'fmcg.sop.exception'), ('res_id', '=', 0),
            ('create_uid', '=', self.env.uid), ('name', '=like', 'sop-register-%.csv'),
        ]).unlink()
        attachment = Attachment.create({
            'name': 'sop-register-%s.csv' % month,
            'datas': base64.b64encode(out.getvalue().encode('utf-8-sig')),
            'mimetype': 'text/csv',
            'res_model': 'fmcg.sop.exception',
            'res_id': 0,
            'public': False,
        })
        return {'type': 'ir.actions.act_url', 'target': 'self',
                'url': '/web/content/%d?download=true' % attachment.id}


class ReportSopExecutive(models.AbstractModel):
    _name = 'report.fmcg_sop_integrity.report_sop_executive'
    _description = 'S&OP Executive Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        data = data or {}
        Exc = self.env['fmcg.sop.exception']
        Exc._cockpit_check_user()
        period = data.get('period', 'month')
        cockpit = Exc.cockpit_data(period)  # gated by _cockpit_check_user
        bounds = Exc._cockpit_bounds(period)
        now = fields.Datetime.now()
        register = [{
            'name': r.name, 'rule': Exc._cockpit_selection_label(r, 'rule'),
            'document': Exc._cockpit_document_name(r), 'partner': r.partner_id.name or '',
            'amount': r.amount_at_block, 'state': Exc._cockpit_selection_label(r, 'state'),
            'age_days': (now - r.create_date).days,
        } for r in Exc._cockpit_register_rows(bounds, open_only=True)]
        lots = self.env['stock.lot'].sudo().browse(
            cockpit['money']['wc_at_risk']['near_expiry']['ids']).exists().sorted(
            lambda lot: (lot.expiration_date or now, lot.id))
        lot_rows = [{
            'name': lot.name, 'product': lot.product_id.display_name,
            'expiry': Exc._cockpit_local(lot.expiration_date).strftime('%Y-%m-%d')
            if lot.expiration_date else '',
            'days_left': (lot.expiration_date - now).days if lot.expiration_date else None,
            'qty': lot.product_qty,
        } for lot in lots]
        vendor_rows = [{
            'vendor': s.partner_id.name or '', 'product': s.product_tmpl_id.name or '',
            'lead_time': s.fmcg_actual_lead_time, 'deliveries': s.fmcg_delivery_count,
        } for s in Exc._cockpit_report_vendors()]
        return {
            'doc_ids': docids,
            'doc_model': 'fmcg.sop.exception',
            'cockpit': cockpit,
            'register': register,
            'lots': lot_rows,
            'vendors': vendor_rows,
            'fmt': Exc._fmcg_rp,
            'company': self.env.company,
            'printed_at': Exc._cockpit_local(now).strftime('%Y-%m-%d %H:%M'),
            'funnel_labels': {
                'quotations': _("Quotations"),
                'margin_cleared': _("Margin & forecast cleared"),
                'credit_cleared': _("Credit & SLA cleared"),
                'delivered': _("Delivered"),
            },
        }
