import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

# Document model each approvable rule belongs to.
RULE_MODELS = {
    'margin': 'sale.order', 'zero_cost': 'sale.order', 'forecast': 'sale.order',
    'overdue': 'stock.picking', 'credit': 'stock.picking',
}

OPEN_STATES = ('blocked', 'requested')

# Group allowed to approve each rule; False means the rule can never be overridden.
RULE_GROUPS = {
    'margin': 'sales_team.group_sale_manager',
    'zero_cost': 'sales_team.group_sale_manager',
    'forecast': 'sales_team.group_sale_manager',
    'overdue': 'account.group_account_manager',
    'credit': 'account.group_account_manager',
    'shelf_life': False,
}


RULE_SELECTION = [
    ('margin', "Margin"),
    ('zero_cost', "Zero Cost"),
    ('forecast', "Forecast Cap"),
    ('overdue', "Overdue Invoices"),
    ('credit', "Credit Limit"),
    ('shelf_life', "Shelf Life"),
]


class FmcgSopException(models.Model):
    _name = 'fmcg.sop.exception'
    _description = 'S&OP Exception Register'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _mail_post_access = 'read'
    _order = 'id desc'

    name = fields.Char(string="Reference", readonly=True, copy=False, default='New')
    rule = fields.Selection(RULE_SELECTION, required=True, index=True)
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
    amount_at_block = fields.Float(
        string="Amount at Block", readonly=True,
        help="Rupiah the block protected, valued by the guard at the moment of the (latest) "
             "blocked attempt. Summed by the cockpit's Rupiah protected.")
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
        try:
            with self.env.registry.cursor() as cr:
                self.env(cr=cr, su=True)['fmcg.sop.exception']._fmcg_write_failures(
                    record, failures)
        except Exception:
            # the block itself must still reach the user, even if the register row is lost
            _logger.exception("S&OP exception could not be logged for %s,%s", record._name, record.id)

    @api.model
    def _fmcg_write_failures(self, record, failures):
        """Create or update one register row per failure, in this environment's transaction."""
        Exc = self.sudo()
        # one row per rule and product: lines of one attempt that share it add up
        amounts = {}
        for f in failures:
            key = (f['rule'], f['product_id'])
            amounts[key] = amounts.get(key, 0.0) + f.get('amount', 0.0)
        for f in failures:
            f = dict(f)
            f.pop('amount', None)
            amount = amounts[(f['rule'], f['product_id'])]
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
                    'amount_at_block': amount,
                })
            else:
                Exc.create({
                    **f,
                    'amount_at_block': amount,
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

    def action_request_override(self):
        for rec in self:
            if rec.state != 'blocked':
                raise UserError(_("Only a blocked exception can be sent for approval."))
            if not RULE_GROUPS[rec.rule]:
                raise UserError(_("The %s rule cannot be overridden.", rec.rule))
            rec._check_document()
            rec.env[rec.res_model].browse(rec.res_id).check_access('write')
            rec.sudo().write({'state': 'requested', 'requested_by': rec.env.uid})
            rec.sudo().message_post(body=_("Override requested by %s.", rec.env.user.name))
            rec._fmcg_schedule_approver_todos()
        return True

    TODO_XMLID = 'mail.mail_activity_data_todo'
    TODO_DEADLINE_DAYS = 2

    def _fmcg_approvers(self):
        """Active internal users of the rule's approver group (implied members included),
        without the requester and the user whose action was blocked."""
        self.ensure_one()
        xmlid = RULE_GROUPS.get(self.rule)
        if not xmlid:
            return self.env['res.users']
        users = self.env.ref(xmlid).sudo().users.filtered(lambda u: u.active and not u.share)
        return users - self.requested_by - self.create_uid

    def _fmcg_open_todos(self):
        return self.env['mail.activity'].sudo().search([
            ('res_model', '=', self._name), ('res_id', 'in', self.ids),
            ('activity_type_id', '=', self.env.ref(self.TODO_XMLID).id),
            ('automated', '=', True)])

    @api.model
    def _fmcg_cancel_document_todos(self, model, ids):
        """The document closed outside the decision flow: drop the approvers' open To-Dos."""
        self.sudo().search([
            ('res_model', '=', model), ('res_id', 'in', ids), ('state', '=', 'requested'),
        ])._fmcg_cancel_todos()

    def _fmcg_schedule_approver_todos(self):
        """One To-Do per eligible approver on this row; returns the created activities."""
        self.ensure_one()
        row = self.sudo().with_context(mail_activity_quick_update=True)
        deadline = fields.Date.context_today(self) + timedelta(days=self.TODO_DEADLINE_DAYS)
        rule_label = dict(self._fields['rule'].selection)[self.rule]
        doc = self.env[self.res_model].sudo().browse(self.res_id)
        note = _("%(rule)s on %(doc)s: measured %(measured)s against %(threshold)s.",
                 rule=rule_label, doc=doc.display_name if doc.exists() else '',
                 measured=self.measured_value, threshold=self.threshold)
        activities = self.env['mail.activity']
        for user in self._fmcg_approvers():
            activities |= row.activity_schedule(
                self.TODO_XMLID, date_deadline=deadline,
                summary=_("Approve S&OP exception %s", self.name),
                note=note, user_id=user.id)
        return activities

    def _fmcg_schedule_missing_todos(self):
        """Shell helper: To-Dos for requested rows that have none yet (idempotent)."""
        rows = self.sudo().search([('state', '=', 'requested')]) if not self else self
        for row in rows.filtered(lambda r: r.state == 'requested' and not r._fmcg_open_todos()):
            row._fmcg_schedule_approver_todos()

    def _fmcg_close_todos(self, feedback):
        for row in self.sudo():
            row.activity_feedback([self.TODO_XMLID], feedback=feedback)

    def _fmcg_cancel_todos(self):
        for row in self.sudo():
            row.activity_unlink([self.TODO_XMLID])

    def _check_document(self, open_only=False):
        """The row must point to the right, existing (and for approval, still open) document."""
        self.ensure_one()
        if self.res_model != RULE_MODELS.get(self.rule):
            raise UserError(_("This exception does not belong to a document of the expected type."))
        doc = self.env[self.res_model].sudo().browse(self.res_id)
        if not doc.exists():
            raise UserError(_("The document of this exception no longer exists."))
        if open_only:
            closed = doc.state not in ('draft', 'sent') if doc._name == 'sale.order' \
                else doc.state in ('done', 'cancel')
            if closed:
                raise UserError(_("The document is no longer open; the override cannot be applied."))

    def _check_decider(self):
        """Group per rule, state `requested`, and decider != requester."""
        self.ensure_one()
        group = RULE_GROUPS[self.rule]
        if not group:
            raise UserError(_("The %s rule cannot be overridden.", self.rule))
        if not self.env.user.has_group(group):
            raise AccessError(_("You are not allowed to decide this exception."))
        if self.state != 'requested':
            raise UserError(_("Only an exception with a requested override can be decided."))
        if self.env.user == self.requested_by:
            raise UserError(_("Requester cannot approve their own exception"))
        if self.env.user == self.create_uid:
            raise UserError(_("The user whose action was blocked cannot approve this exception"))
        self._check_document()

    def _decide(self, state):
        for rec in self:
            rec._check_decider()
            rec.sudo().write({
                'state': state,
                'approved_by': rec.env.uid,
                'approved_on': fields.Datetime.now(),
            })
            rec.sudo().message_post(body=_("Override %(state)s by %(user)s.",
                                           state=state, user=rec.env.user.name))
            rec._fmcg_close_todos(_("%(state)s by %(user)s", state=state.capitalize(),
                                    user=rec.env.user.name))

    def action_approve(self):
        """Approve; the flag set on the document releases every rule of this approver's group on it."""
        for rec in self:
            rec._check_document(open_only=True)
        self._decide('approved')
        for rec in self:
            doc = rec.env[rec.res_model].sudo().browse(rec.res_id)
            if rec.res_model == 'sale.order':
                doc.is_sop_manager_approved = True
            elif rec.res_model == 'stock.picking':
                doc.fmcg_credit_released = True
            rec._release_siblings()
        return True

    def _release_siblings(self):
        """The flag released every rule of this group on the document: record that decision too."""
        self.ensure_one()
        siblings = self.sudo().search([
            ('res_model', '=', self.res_model), ('res_id', '=', self.res_id),
            ('state', 'in', OPEN_STATES), ('id', '!=', self.id),
        ]).filtered(lambda r: RULE_GROUPS[r.rule] == RULE_GROUPS[self.rule])
        siblings.write({
            'state': 'approved', 'approved_by': self.approved_by.id,
            'approved_on': self.approved_on})
        for sibling in siblings:
            sibling.message_post(body=_("Released together with %s.", self.name))
        siblings._fmcg_close_todos(_("Approved by %s", self.approved_by.name))

    def action_reject(self):
        self._decide('rejected')
        return True

    playbook_count = fields.Integer(compute='_compute_playbook_count')

    @api.depends('rule')
    def _compute_playbook_count(self):
        Article = self.env['fmcg.playbook.article']
        counts = {}
        if Article.has_access('read'):
            counts = dict(Article.sudo()._read_group(
                [('rule', 'in', self.mapped('rule'))], ['rule'], ['__count']))
        for rec in self:
            rec.playbook_count = counts.get(rec.rule, 0)

    def action_open_playbook(self):
        self.ensure_one()
        articles = self.env['fmcg.playbook.article'].search([('rule', '=', self.rule)])
        action = {'type': 'ir.actions.act_window', 'name': _("S&OP Playbook"),
                  'res_model': 'fmcg.playbook.article'}
        if len(articles) == 1:
            return {**action, 'view_mode': 'form', 'res_id': articles.id}
        return {**action, 'view_mode': 'list,form', 'domain': [('rule', '=', self.rule)]}
