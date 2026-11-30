from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    fmcg_credit_released = fields.Boolean(
        string="Credit Released", copy=False, readonly=True, tracking=True,
        help="Set when an accounting manager approved this delivery past the credit and "
             "overdue holds. Shelf-life holds still apply.")

    def _check_credit_release_right(self, vals):
        # only the register approval path (sudo) may release the credit and overdue holds
        if vals.get('fmcg_credit_released') and not self.env.su:
            raise AccessError(_("The credit release is set by an approved S&OP exception only."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._check_credit_release_right(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._check_credit_release_right(vals)
        return super().write(vals)

    def button_validate(self):
        messages = []
        # any transfer ending at a customer is held; vendor returns (to a supplier) never are
        for picking in self.filtered(lambda p: p.location_dest_id.usage == 'customer'):
            failures = picking._fmcg_delivery_failures()
            if failures:
                self.env['fmcg.sop.exception']._log_failures(picking, failures)
                messages += [f['message'] for f in failures]
        if messages:
            raise UserError("\n".join(messages))
        return super().button_validate()

    def _fmcg_delivery_failures(self):
        """Return the list of delivery hold failures (register row dicts) for this picking."""
        self.ensure_one()
        failures = []
        customer = self.partner_id.commercial_partner_id.sudo()
        if customer and not self.fmcg_credit_released:
            failures += self._fmcg_credit_failures(customer)
        failures += self._fmcg_shelf_life_failures(customer)
        return failures

    def _fmcg_held_value(self):
        """Value of the delivery at the sales-order price (cost without an order line);
        cancelled moves are not part of it."""
        self.ensure_one()
        return sum(
            move.product_uom_qty * (move.sale_line_id.price_unit or move.product_id.standard_price)
            for move in self.sudo().move_ids.filtered(lambda m: m.state != 'cancel'))

    def _fmcg_credit_failures(self, customer):
        failures = []
        held_value = self._fmcg_held_value()
        today = fields.Date.context_today(self)
        overdue = customer._fmcg_overdue_invoices()
        if overdue:
            days = max((today - d).days for d in overdue.mapped('invoice_date_due'))
            failures.append({
                'rule': 'overdue', 'partner_id': customer.id, 'product_id': False,
                'measured_value': days, 'threshold': customer.fmcg_max_overdue_days,
                'amount': held_value,
                'message': _(
                    "%(picking)s: customer %(partner)s has overdue invoices "
                    "(oldest %(days)s days past due, limit %(limit)s)",
                    picking=self.name, partner=customer.display_name, days=days,
                    limit=customer.fmcg_max_overdue_days),
            })
        if customer.use_partner_credit_limit and float_compare(
                customer.credit, customer.credit_limit,
                precision_rounding=self.company_id.currency_id.rounding) > 0:
            failures.append({
                'rule': 'credit', 'partner_id': customer.id, 'product_id': False,
                'measured_value': customer.credit, 'threshold': customer.credit_limit,
                'amount': held_value,
                'message': _(
                    "%(picking)s: receivable %(credit)s exceeds credit limit %(limit)s",
                    picking=self.name, credit="{:,.2f}".format(customer.credit),
                    limit="{:,.2f}".format(customer.credit_limit)),
            })
        return failures

    def _fmcg_shelf_life_failures(self, customer):
        failures = []
        required = customer.fmcg_min_shelf_life_days if customer else \
            self.env['res.partner'].default_get(['fmcg_min_shelf_life_days'])['fmcg_min_shelf_life_days']
        today = fields.Date.context_today(self)
        for line in self.move_line_ids.filtered(
                lambda l: l.product_id.use_expiration_date and l.quantity > 0):
            lot = line.lot_id
            expiry = lot.expiration_date
            remaining = (fields.Datetime.context_timestamp(self, expiry).date() - today).days \
                if expiry else 0
            if expiry and remaining >= required:
                continue
            failures.append({
                'rule': 'shelf_life', 'partner_id': customer.id or False,
                'product_id': line.product_id.id,
                'measured_value': remaining, 'threshold': required,
                'amount': line.quantity * line.product_id.sudo().standard_price,
                'message': _(
                    "%(picking)s: lot %(lot)s of %(product)s has %(days)s days shelf life "
                    "left, customer requires %(required)s",
                    picking=self.name, lot=lot.name or _("(none)"),
                    product=line.product_id.display_name, days=remaining, required=required),
            })
        return failures

    def action_cancel(self):
        res = super().action_cancel()
        self.env['fmcg.sop.exception']._fmcg_cancel_document_todos('stock.picking', self.ids)
        return res

    def _action_done(self):
        res = super()._action_done()
        self.env['fmcg.sop.exception']._fmcg_cancel_document_todos('stock.picking', self.ids)
        for picking in self.filtered(
                lambda p: p.state == 'done' and p.picking_type_code == 'incoming'
                and p.purchase_id.date_approve and not p.return_id and p.date_done):
            days = (picking.date_done - picking.purchase_id.date_approve).total_seconds() / 86400
            received = picking.move_ids.filtered(lambda m: m.state == 'done').product_id
            partner = picking.purchase_id.partner_id
            sellers = self.env['product.supplierinfo'].sudo().search([
                ('partner_id', 'in', (partner | partner.commercial_partner_id).ids),
                ('product_tmpl_id', 'in', received.product_tmpl_id.ids),
                '|', ('product_id', '=', False), ('product_id', 'in', received.ids),
                ('company_id', 'in', [False, picking.company_id.id]),
            ])
            sellers._fmcg_register_lead_time(days)
        return res
