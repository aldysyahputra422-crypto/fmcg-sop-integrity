from collections import defaultdict

from dateutil.relativedelta import relativedelta

from odoo import _, fields, models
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
        for order in self.filtered(lambda o: not o.is_sop_manager_approved):
            failures = order._fmcg_sop_failures()
            if failures:
                self.env['fmcg.sop.exception']._log_failures(order, failures)
                messages += [f['message'] for f in failures]
        if messages:
            raise UserError("\n".join(messages))
        return super().action_confirm()

    def write(self, vals):
        if 'is_sop_manager_approved' in vals and not self.env.su \
                and not self.env.user.has_group('sales_team.group_sale_manager'):
            raise AccessError(_("Only a sales manager can approve an order past the S&OP guard."))
        if 'order_line' in vals:
            vals = dict(vals, is_sop_manager_approved=vals.get('is_sop_manager_approved', False))
        return super().write(vals)

    def _fmcg_sop_failures(self):
        """Return the list of S&OP rule failures (register row dicts) for this order."""
        self.ensure_one()
        failures = []
        partner = self.partner_id.id
        lines = self.order_line.filtered(lambda l: not l.display_type and l.product_id)

        if lines and float_compare(self.margin_percent, MIN_MARGIN, precision_digits=4) < 0:
            failures.append({
                'rule': 'margin', 'partner_id': partner, 'product_id': False,
                'measured_value': self.margin_percent, 'threshold': MIN_MARGIN,
                'message': _("%(order)s: margin %(margin).2f%% < %(min).2f%%",
                             order=self.name, margin=self.margin_percent * 100,
                             min=MIN_MARGIN * 100),
            })

        for line in lines:
            if line.product_id.type == 'consu' and not line.purchase_price:
                failures.append({
                    'rule': 'zero_cost', 'partner_id': partner,
                    'product_id': line.product_id.id,
                    'measured_value': 0.0, 'threshold': 0.0,
                    'message': _("%(order)s: %(product)s has no cost",
                                 order=self.name, product=line.product_id.display_name),
                })

        failures += self._fmcg_forecast_failures(lines)
        return failures

    def _fmcg_forecast_failures(self, lines):
        today = fields.Date.context_today(self)
        start = fields.Datetime.to_datetime(today.replace(day=1))
        end = start + relativedelta(months=1)
        this_qty = defaultdict(float)
        for line in lines:
            product = line.product_id
            if product.fmcg_forecast_cap > 0:
                this_qty[product] += line.product_uom._compute_quantity(
                    line.product_uom_qty, product.uom_id)
        failures = []
        for product, qty in this_qty.items():
            confirmed = self.env['sale.order.line'].search([
                ('product_id', '=', product.id),
                ('state', 'in', ('sale', 'done')),
                ('order_id', '!=', self.id),
                ('order_id.partner_id', 'child_of', self.partner_id.commercial_partner_id.id),
                ('order_id.date_order', '>=', start),
                ('order_id.date_order', '<', end),
            ])
            total = qty + sum(
                l.product_uom._compute_quantity(l.product_uom_qty, product.uom_id)
                for l in confirmed)
            limit = product.fmcg_forecast_cap * FORECAST_FACTOR
            if float_compare(total, limit, precision_rounding=product.uom_id.rounding) > 0:
                failures.append({
                    'rule': 'forecast', 'partner_id': self.partner_id.id,
                    'product_id': product.id, 'measured_value': total, 'threshold': limit,
                    'message': _("%(order)s: %(product)s %(qty)s exceeds 150%% of monthly "
                                 "forecast cap (%(limit)s)",
                                 order=self.name, product=product.display_name,
                                 qty=total, limit=limit),
                })
        return failures
