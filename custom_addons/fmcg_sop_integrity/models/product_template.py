import math
from collections import defaultdict
from datetime import timedelta
from statistics import mean, stdev

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    fmcg_forecast_cap = fields.Float(
        string="Monthly Forecast Cap",
        digits='Product Unit of Measure',
        help="Per customer per calendar month, in product UoM. 0 = no cap.",
    )
    fmcg_daily_demand = fields.Float(
        string="Daily Demand", compute='_compute_fmcg_safety_stock',
        digits='Product Unit of Measure',
        help="Mean daily customer deliveries over the last 84 days.")
    fmcg_demand_std = fields.Float(
        string="Demand Std Dev", compute='_compute_fmcg_safety_stock',
        digits='Product Unit of Measure')
    fmcg_lead_time_days = fields.Float(
        string="Lead Time (days)", compute='_compute_fmcg_safety_stock', digits=(16, 2),
        help="Measured vendor lead time, or the vendor delay until receipts are measured.")
    fmcg_lead_time_std = fields.Float(
        string="Lead Time Std Dev", compute='_compute_fmcg_safety_stock', digits=(16, 2))
    fmcg_safety_stock = fields.Float(
        string="Safety Stock", compute='_compute_fmcg_safety_stock',
        digits='Product Unit of Measure',
        help="z * sqrt(L * sigma_d^2 + d^2 * sigma_L^2)")
    fmcg_reorder_point = fields.Float(
        string="Reorder Point", compute='_compute_fmcg_safety_stock',
        digits='Product Unit of Measure',
        help="Daily demand * lead time + safety stock.")
    fmcg_stock_alert = fields.Boolean(
        string="Below Reorder Point", compute='_compute_fmcg_stock_alert',
        search='_search_fmcg_stock_alert')

    def _fmcg_main_seller(self):
        """First vendor line (sequence, id) valid for the current company."""
        self.ensure_one()
        company = self.env.company
        return self.seller_ids.filtered(
            lambda s: not s.company_id or s.company_id == company
        ).sorted(lambda s: (s.sequence, s.id))[:1]

    def _fmcg_demand_stats(self, days=84):
        """(mean, sample std) of daily customer deliveries, zero-filled over
        `days` daily buckets ending today, in the template's UoM."""
        self.ensure_one()
        today = fields.Datetime.now().date()
        start = today - timedelta(days=days - 1)
        moves = self.env['stock.move'].sudo().search([
            ('state', '=', 'done'),
            ('company_id', '=', self.env.company.id),
            ('location_dest_id.usage', '=', 'customer'),
            ('product_id', 'in', self.product_variant_ids.ids),
            ('date', '>=', fields.Datetime.to_datetime(start)),
        ])
        if not moves:
            return 0.0, 0.0
        buckets = defaultdict(float)
        for move in moves:
            qty = move.product_uom._compute_quantity(move.quantity, self.uom_id)
            buckets[move.date.date()] += qty
        series = [buckets.get(start + timedelta(days=i), 0.0)
                  for i in range(days)]
        return mean(series), stdev(series)

    @api.depends_context('company')
    def _compute_fmcg_safety_stock(self):
        z = float(self.env['ir.config_parameter'].sudo().get_param(
            'fmcg_sop_integrity.service_level_z', '1.65'))
        for tmpl in self:
            seller = tmpl._fmcg_main_seller()
            demand, demand_std = tmpl._fmcg_demand_stats()
            lead = lead_std = safety = rop = 0.0
            if seller:
                lead = (seller.fmcg_actual_lead_time
                        if seller.fmcg_delivery_count > 0 else float(seller.delay))
                lead_std = (seller.fmcg_lead_time_variance ** 0.5
                            if seller.fmcg_delivery_count > 1 else 0.0)
                safety = z * (lead * demand_std ** 2 + demand ** 2 * lead_std ** 2) ** 0.5
                rop = demand * lead + safety
            tmpl.fmcg_daily_demand = demand
            tmpl.fmcg_demand_std = demand_std
            tmpl.fmcg_lead_time_days = lead
            tmpl.fmcg_lead_time_std = lead_std
            tmpl.fmcg_safety_stock = safety
            tmpl.fmcg_reorder_point = rop

    @api.depends_context('company', 'warehouse_id', 'location')
    def _compute_fmcg_stock_alert(self):
        for tmpl in self:
            rop = tmpl.fmcg_reorder_point
            tmpl.fmcg_stock_alert = bool(
                tmpl.is_storable and rop > 0 and tmpl.qty_available < rop)

    def _search_fmcg_stock_alert(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise UserError(self.env._("Unsupported search on Below Reorder Point."))
        candidates = self.search([('is_storable', '=', True), ('seller_ids', '!=', False)])
        alerted = candidates.filtered('fmcg_stock_alert')
        positive = (operator == '=') == value
        return [('id', 'in' if positive else 'not in', alerted.ids)]

    def action_fmcg_apply_reorder_rule(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(self.env._("Only stock managers can apply reorder rules."))
        warehouse = self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1)
        if not warehouse:
            raise UserError(self.env._("No warehouse found for the current company."))
        orderpoints = self.env['stock.warehouse.orderpoint']
        for tmpl in self:
            if tmpl.fmcg_reorder_point <= 0:
                # an existing, hand-tuned rule must not be weakened to a minimum of 0
                raise UserError(self.env._(
                    "No reorder point yet for %s (no demand history or no vendor).",
                    tmpl.display_name))
            minimum = math.ceil(tmpl.fmcg_reorder_point)
            for product in tmpl.product_variant_ids:
                rule = orderpoints.with_context(active_test=False).search([
                    ('product_id', '=', product.id),
                    ('warehouse_id', '=', warehouse.id),
                    ('location_id', '=', warehouse.lot_stock_id.id),
                ], limit=1)
                if rule:
                    rule.write({
                        'active': True,
                        'product_min_qty': minimum,
                        'product_max_qty': max(rule.product_max_qty, minimum),
                    })
                else:
                    orderpoints.create({
                        'product_id': product.id,
                        'warehouse_id': warehouse.id,
                        'location_id': warehouse.lot_stock_id.id,
                        'product_min_qty': minimum,
                        'product_max_qty': minimum,
                    })
        return True
