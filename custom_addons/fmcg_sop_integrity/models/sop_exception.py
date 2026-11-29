from odoo import api, fields, models
from odoo.exceptions import UserError

OPEN_STATES = ('blocked', 'requested')


class FmcgSopException(models.Model):
    _name = 'fmcg.sop.exception'
    _description = 'S&OP Exception Register'
    _inherit = ['mail.thread']
    _order = 'id desc'

    name = fields.Char(string="Reference", readonly=True, copy=False, default='New')
    rule = fields.Selection([
        ('margin', "Margin"),
        ('zero_cost', "Zero Cost"),
        ('forecast', "Forecast Cap"),
        ('overdue', "Overdue Invoices"),
        ('credit', "Credit Limit"),
        ('shelf_life', "Shelf Life"),
    ], required=True, index=True)
    res_model = fields.Char(index=True)
    res_id = fields.Integer(index=True)
    document_ref = fields.Reference(
        selection=[('sale.order', "Sales Order"), ('stock.picking', "Transfer"),
                   ('purchase.order', "Purchase Order")],
        compute='_compute_document_ref', string="Document")
    partner_id = fields.Many2one('res.partner', string="Customer")
    product_id = fields.Many2one('product.product', string="Product")
    measured_value = fields.Float(digits=(16, 4))
    threshold = fields.Float(digits=(16, 4))
    message = fields.Text()
    state = fields.Selection([
        ('blocked', "Blocked"),
        ('requested', "Approval Requested"),
        ('approved', "Approved"),
        ('rejected', "Rejected"),
    ], default='blocked', required=True, tracking=True, index=True)
    attempt_count = fields.Integer(default=1)
    last_attempt = fields.Datetime()
    requested_by = fields.Many2one('res.users')
    approved_by = fields.Many2one('res.users')
    approved_on = fields.Datetime()
    decision_note = fields.Text()
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.depends('res_model', 'res_id')
    def _compute_document_ref(self):
        for rec in self:
            if rec.res_model in self.env and rec.res_id:
                rec.document_ref = '%s,%s' % (rec.res_model, rec.res_id)
            else:
                rec.document_ref = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('fmcg.sop.exception') or 'New'
        return super().create(vals_list)

    @api.model
    def _log_failures(self, record, failures):
        """Write register rows on a fresh cursor so they survive the UserError rollback."""
        with self.env.registry.cursor() as cr:
            Exc = self.env(cr=cr, su=True)['fmcg.sop.exception']
            for f in failures:
                row = Exc.search([
                    ('res_model', '=', record._name), ('res_id', '=', record.id),
                    ('rule', '=', f['rule']), ('product_id', '=', f['product_id']),
                    ('state', 'in', OPEN_STATES)], limit=1)
                if row:
                    row.write({
                        'attempt_count': row.attempt_count + 1,
                        'last_attempt': fields.Datetime.now(),
                        'message': f['message'],
                        'measured_value': f['measured_value'],
                    })
                else:
                    Exc.create({
                        **f,
                        'res_model': record._name,
                        'res_id': record.id,
                        'last_attempt': fields.Datetime.now(),
                        'company_id': record.company_id.id,
                    })

    @api.model
    def _log_and_raise(self, record, failures):
        if not failures:
            return
        self._log_failures(record, failures)
        raise UserError("\n".join(f['message'] for f in failures))
