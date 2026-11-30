from collections import defaultdict
from datetime import datetime

import pytz
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

MIN_MARGIN = 0.08
FORECAST_FACTOR = 1.5


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    is_sop_manager_approved = fields.Boolean(
        string="S&OP Manager Approved", copy=False, tracking=True,
        help="Set by a sales manager to let this order bypass the S&OP sale guard. "
             "Reset whenever the order lines change.")

    def action_confirm(self):
        messages = []
        pending = defaultdict(float)  # forecast qty of the orders of this batch, per customer+product
        for order in self:
            if order.is_sop_manager_approved:
                order._fmcg_add_pending(pending, order._fmcg_lines())
                continue
            failures = order._fmcg_sop_failures(pending)
            if failures:
                self.env['fmcg.sop.exception']._log_failures(order, failures)
                messages += [f['message'] for f in failures]
        if messages:
            raise UserError("\n".join(messages))
        res = super().action_confirm()
        self.env['fmcg.sop.exception']._fmcg_cancel_document_todos('sale.order', self.ids)
        return res

    def _action_cancel(self):
        # not action_cancel: on a sent order that only opens the cancel wizard
        res = super()._action_cancel()
        self.env['fmcg.sop.exception']._fmcg_cancel_document_todos('sale.order', self.ids)
        return res

    def _check_sop_approval_right(self, vals):
        # only the register approval path (sudo) may set the flag
        if vals.get('is_sop_manager_approved') and not self.env.su:
            raise AccessError(_("An order is approved past the S&OP guard through an approved exception only."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._check_sop_approval_right(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._check_sop_approval_right(vals)
        if 'order_line' in vals:
            vals = dict(vals, is_sop_manager_approved=vals.get('is_sop_manager_approved', False))
        res = super().write(vals)
        if vals.keys() & {'partner_id', 'pricelist_id'}:
            self._fmcg_reset_approval()
        return res

    def _fmcg_reset_approval(self):
        open_orders = self.filtered(lambda o: o.state in ('draft', 'sent'))
        # a request made before the edit must not be approvable afterwards
        requested = self.env['fmcg.sop.exception'].sudo().search([
            ('res_model', '=', 'sale.order'), ('res_id', 'in', open_orders.ids),
            ('state', '=', 'requested')])
        requested._fmcg_cancel_todos()
        requested.write({'state': 'blocked', 'requested_by': False})
        orders = open_orders.filtered('is_sop_manager_approved')
        if orders:
            orders.sudo().write({'is_sop_manager_approved': False})

    def _fmcg_lines(self):
        return self.order_line.filtered(lambda l: not l.display_type and l.product_id)

    def _fmcg_sop_failures(self, pending=None):
        """Return the list of S&OP rule failures (register row dicts) for this order."""
        self.ensure_one()
        if pending is None:
            pending = defaultdict(float)
        failures = []
        partner = self.partner_id.id
        lines = self._fmcg_lines()

        gap = self._fmcg_margin_gap_amount()
        if lines and float_compare(self.margin_percent, MIN_MARGIN, precision_digits=4) < 0:
            failures.append({
                'rule': 'margin', 'partner_id': partner, 'product_id': False,
                'measured_value': self.margin_percent, 'threshold': MIN_MARGIN,
                'amount': gap,
                'message': _("%(order)s: margin %(margin).2f%% < %(min).2f%%",
                             order=self.name, margin=self.margin_percent * 100,
                             min=MIN_MARGIN * 100),
            })

        for line in lines:
            if line.product_id.type == 'consu' and not line.purchase_price:
                failures.append({
                    'rule': 'zero_cost', 'partner_id': partner,
                    'product_id': line.product_id.id,
                    'measured_value': 0.0, 'threshold': 0.0, 'amount': gap,
                    'message': _("%(order)s: %(product)s has no cost",
                                 order=self.name, product=line.product_id.display_name),
                })

        failures += self._fmcg_forecast_failures(lines, pending)
        return failures

    def _fmcg_margin_gap_amount(self):
        """Rupiah below the margin floor: max(0, 8% x untaxed - margin), at this moment."""
        self.ensure_one()
        order = self.sudo()
        return max(0.0, MIN_MARGIN * order.amount_untaxed - order.margin)

    def _fmcg_forecast_qty(self, lines):
        qty = defaultdict(float)
        for line in lines:
            product = line.product_id
            if product.fmcg_forecast_cap > 0:
                qty[product] += line.product_uom._compute_quantity(
                    line.product_uom_qty, product.uom_id)
        return qty

    def _fmcg_add_pending(self, pending, lines):
        for product, qty in self._fmcg_forecast_qty(lines).items():
            pending[(self.partner_id.commercial_partner_id.id, product.id)] += qty

    def _fmcg_forecast_failures(self, lines, pending):
        # calendar month in the user's timezone, as naive UTC bounds for date_order
        tz = pytz.timezone(self.env.user.tz or 'UTC')
        now_local = pytz.utc.localize(fields.Datetime.now()).astimezone(tz)
        first = datetime(now_local.year, now_local.month, 1)

        def to_utc(naive_local):
            return tz.localize(naive_local).astimezone(pytz.utc).replace(tzinfo=None)

        start = to_utc(first)
        end = to_utc(first + relativedelta(months=1))
        this_qty = self._fmcg_forecast_qty(lines)
        failures = []
        for product, qty in this_qty.items():
            key = (self.partner_id.commercial_partner_id.id, product.id)
            confirmed = self.env['sale.order.line'].sudo().search([
                ('product_id', '=', product.id),
                ('state', '=', 'sale'),
                ('order_id', '!=', self.id),
                ('order_id.partner_id', 'child_of', self.partner_id.commercial_partner_id.id),
                ('order_id.date_order', '>=', start),
                ('order_id.date_order', '<', end),
            ])
            total = qty + pending[key] + sum(
                l.product_uom._compute_quantity(l.product_uom_qty, product.uom_id)
                for l in confirmed)
            limit = product.fmcg_forecast_cap * FORECAST_FACTOR
            if float_compare(total, limit, precision_rounding=product.uom_id.rounding) > 0:
                failures.append({
                    'rule': 'forecast', 'partner_id': self.partner_id.id,
                    'product_id': product.id, 'measured_value': total, 'threshold': limit,
                    'amount': max(0.0, total - limit) * product.sudo().standard_price,
                    'message': _("%(order)s: %(product)s %(qty)s exceeds 150%% of monthly "
                                 "forecast cap (%(limit)s)",
                                 order=self.name, product=product.display_name,
                                 qty=total, limit=limit),
                })
        self._fmcg_add_pending(pending, lines)
        return failures


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    _SOP_WATCHED = ('product_id', 'product_uom_qty', 'product_uom', 'price_unit', 'discount',
                    'purchase_price')

    def _fmcg_reset_approval(self):
        self.order_id._fmcg_reset_approval()

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._fmcg_reset_approval()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if any(f in vals for f in self._SOP_WATCHED):
            self._fmcg_reset_approval()
        return res

    def unlink(self):
        orders = self.order_id
        res = super().unlink()
        orders._fmcg_reset_approval()
        return res
