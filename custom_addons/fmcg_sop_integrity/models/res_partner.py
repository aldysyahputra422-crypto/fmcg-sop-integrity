from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    fmcg_max_overdue_days = fields.Integer(string="Max Overdue Days", default=14)
    fmcg_min_shelf_life_days = fields.Integer(string="Min Shelf Life (days)", default=30)
    fmcg_overdue_amount = fields.Float(
        string="Overdue Amount", compute='_compute_fmcg_overdue_amount',
        search='_search_fmcg_overdue_amount',
        help="Open receivable of invoices past due by more than the allowed overdue days.")

    def _fmcg_overdue_invoices(self):
        """Posted, unpaid customer invoices of this partner's commercial entity (and its
        contacts) overdue beyond its tolerance. Read with sudo: stock users cannot see invoices."""
        # an unsaved contact (form onchange) has no invoices: its commercial partner is a NewId
        commercial = self.commercial_partner_id._origin
        if not commercial:
            return self.env['account.move']
        commercial.ensure_one()
        today = fields.Date.context_today(self)
        return self.env['account.move'].sudo().search([
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            ('payment_state', 'in', ('not_paid', 'partial')),
            ('partner_id', 'child_of', commercial.id),
            ('invoice_date_due', '<', today - timedelta(days=commercial.fmcg_max_overdue_days)),
        ])

    @api.depends('fmcg_max_overdue_days')
    def _compute_fmcg_overdue_amount(self):
        for partner in self:
            partner.fmcg_overdue_amount = sum(
                partner._fmcg_overdue_invoices().mapped('amount_residual'))

    def _search_fmcg_overdue_amount(self, operator, value):
        if operator != '>' or value != 0:
            raise UserError(self.env._("Overdue Amount can only be searched with '> 0'."))
        today = fields.Date.context_today(self)
        invoices = self.env['account.move'].sudo().search([
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            ('payment_state', 'in', ('not_paid', 'partial')),
            ('invoice_date_due', '<', today),
        ])
        ids = set()
        for inv in invoices:
            commercial = inv.commercial_partner_id
            if inv.invoice_date_due < today - timedelta(days=commercial.fmcg_max_overdue_days):
                ids.add(commercial.id)
        return [('id', 'in', list(ids))]
