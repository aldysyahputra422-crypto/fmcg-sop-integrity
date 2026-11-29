from datetime import datetime, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models

from .sale_order import MIN_MARGIN
from .sop_exception import OPEN_STATES

NEAR_EXPIRY_DAYS = 30
TREND_MONTHS = 6
RULES = ('margin', 'zero_cost', 'forecast', 'overdue', 'credit', 'shelf_life')


class FmcgSopException(models.Model):
    _inherit = 'fmcg.sop.exception'

    # ---- helpers ---------------------------------------------------------------------

    @api.model
    def _fmcg_rp(self, amount):
        """Rupiah text: 'Rp 1.234.568', negatives as '-Rp 5.000'."""
        text = "{:,}".format(int(round(abs(amount)))).replace(',', '.')
        return "%sRp %s" % ('-' if round(amount) < 0 else '', text)

    @api.model
    def _cockpit_tz(self):
        return pytz.timezone(self.env.user.tz or 'UTC')

    @api.model
    def _cockpit_utc(self, naive_local):
        return self._cockpit_tz().localize(naive_local).astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def _cockpit_local(self, naive_utc):
        return pytz.utc.localize(naive_utc).astimezone(self._cockpit_tz())

    @api.model
    def _cockpit_month_start(self, offset=0):
        """Naive UTC start of the user's calendar month, `offset` months from the current one."""
        local = self._cockpit_local(fields.Datetime.now())
        first = datetime(local.year, local.month, 1) + relativedelta(months=offset)
        return self._cockpit_utc(first)

    @api.model
    def _cockpit_bounds(self, period):
        now = fields.Datetime.now()
        if period == '30d':
            start = now - timedelta(days=30)
            return {'from': start, 'to': now, 'prev_from': now - timedelta(days=60),
                    'prev_to': start, 'label': _("Last 30 days")}
        start = self._cockpit_month_start()
        return {'from': start, 'to': now, 'prev_from': start - (now - start), 'prev_to': start,
                'label': self._cockpit_local(now).strftime('%B %Y')}

    @api.model
    def _initials(self, names):
        """Up to 4 distinct initials (first letters of the first two words)."""
        out = []
        for name in names:
            words = (name or '').split()
            initials = ''.join(w[0] for w in words[:2]).upper()
            if initials and initials not in out:
                out.append(initials)
        return out[:4]

    @api.model
    def _cockpit_near_expiry_lots(self):
        """On-hand lots expiring within the near-expiry window (already expired included)."""
        return self.env['stock.lot'].sudo().search([
            ('expiration_date', '<=', fields.Datetime.now() + timedelta(days=NEAR_EXPIRY_DAYS)),
            ('product_qty', '>', 0)])

    # ---- money engine ----------------------------------------------------------------

    @api.model
    def _cockpit_money(self, date_from, date_to):
        """Rupiah protected in [date_from, date_to) plus working capital at risk now.
        Read with sudo (aggregate, read-only) so sales users can see the cockpit."""
        rows = self.sudo().search([
            ('create_date', '>=', date_from), ('create_date', '<', date_to)])
        Order = self.env['sale.order'].sudo()
        Picking = self.env['stock.picking'].sudo()

        def docs(model, selected):
            return model.browse(sorted(set(selected.mapped('res_id')))).exists()

        # margin gap: how far below the 8% target the blocked orders sit
        orders = docs(Order, rows.filtered(
            lambda r: r.rule in ('margin', 'zero_cost') and r.res_model == 'sale.order'))
        margin_gap = sum(max(0.0, MIN_MARGIN * o.amount_untaxed - o.margin) for o in orders)

        # forecast: units over the cap at cost
        forecast_rows = rows.filtered(
            lambda r: r.rule == 'forecast' and r.res_model == 'sale.order' and r.product_id)
        forecast_orders = docs(Order, forecast_rows)
        forecast_excess = sum(
            max(0.0, r.measured_value - r.threshold) * r.product_id.standard_price
            for r in forecast_rows if r.res_id in forecast_orders.ids)

        # credit held: open overdue/credit rows, valued at the SO line price (cost as fallback)
        held = docs(Picking, rows.filtered(
            lambda r: r.rule in ('overdue', 'credit') and r.state in OPEN_STATES
            and r.res_model == 'stock.picking'))
        credit_held = sum(
            move.product_uom_qty * (move.sale_line_id.price_unit or move.product_id.standard_price)
            for move in held.move_ids)

        # shelf life: short-dated lines at cost
        # shortcut: re-derives "short-dated" here; mirrors stock.picking._fmcg_shelf_life_failures
        avoided_picks = docs(Picking, rows.filtered(
            lambda r: r.rule == 'shelf_life' and r.res_model == 'stock.picking'))
        today = fields.Date.context_today(self)
        shelf_value = 0.0
        for picking in avoided_picks:
            required = picking.partner_id.commercial_partner_id.fmcg_min_shelf_life_days or \
                self.env['res.partner'].default_get(['fmcg_min_shelf_life_days'])[
                    'fmcg_min_shelf_life_days']
            for line in picking.move_line_ids.filtered(
                    lambda l: l.product_id.use_expiration_date and l.quantity > 0):
                expiry = line.lot_id.expiration_date
                remaining = (fields.Datetime.context_timestamp(self, expiry).date() - today).days \
                    if expiry else 0
                if not expiry or remaining < required:
                    shelf_value += line.quantity * line.product_id.standard_price

        total = margin_gap + forecast_excess + credit_held + shelf_value

        # working capital at risk, now
        partners = self.env['res.partner'].sudo().search([('fmcg_overdue_amount', '>', 0)])
        overdue = sum(partners.mapped('fmcg_overdue_amount'))
        lots = self._cockpit_near_expiry_lots()
        near_expiry = sum(lot.product_qty * lot.product_id.standard_price for lot in lots)

        return {
            'margin_gap': {'value': margin_gap, 'model': 'sale.order', 'ids': orders.ids},
            'forecast_excess': {'value': forecast_excess, 'model': 'sale.order',
                                'ids': forecast_orders.ids},
            'credit_held': {'value': credit_held, 'model': 'stock.picking', 'ids': held.ids},
            'shelf_life_avoided': {'value': shelf_value, 'model': 'stock.picking',
                                   'ids': avoided_picks.ids},
            'total': total,
            'wc_at_risk': {
                'value': overdue + near_expiry,
                'overdue': {'value': overdue, 'model': 'res.partner', 'ids': partners.ids},
                'near_expiry': {'value': near_expiry, 'model': 'stock.lot', 'ids': lots.ids},
            },
        }

    # ---- cockpit payload -------------------------------------------------------------

    @api.model
    def _cockpit_delta(self, value, prev):
        return round((value - prev) / prev * 100, 1) if prev else None

    @api.model
    def cockpit_data(self, period='month'):
        b = self._cockpit_bounds(period)
        Exc = self.sudo()
        money = self._cockpit_money(b['from'], b['to'])
        prev_money = self._cockpit_money(b['prev_from'], b['prev_to'])
        in_period = [('create_date', '>=', b['from']), ('create_date', '<', b['to'])]
        blocked = Exc.search_count(in_period)
        prev_blocked = Exc.search_count([
            ('create_date', '>=', b['prev_from']), ('create_date', '<', b['prev_to'])])
        requested = Exc.search([('state', '=', 'requested')], order='create_date, id')
        return {
            'period': {'from': fields.Datetime.to_string(b['from']),
                       'to': fields.Datetime.to_string(b['to']), 'label': b['label']},
            'kpis': {
                'protected': {'value': money['total'], 'prev': prev_money['total'],
                              'delta_pct': self._cockpit_delta(money['total'], prev_money['total'])},
                'blocked': {'value': blocked, 'prev': prev_blocked,
                            'delta_pct': self._cockpit_delta(blocked, prev_blocked)},
                'awaiting': {'value': len(requested), 'ids': requested.ids},
                'wc_at_risk': {'value': money['wc_at_risk']['value']},
            },
            'money': money,
            'cards': self._cockpit_cards(money, requested),
            'approvals': [{
                'id': r.id, 'name': r.name, 'rule': r.rule, 'partner': r.partner_id.name or '',
                'age_days': (fields.Datetime.now() - r.create_date).days,
            } for r in requested[:5]],
            'calendar': self._cockpit_calendar(),
            'funnel': self._cockpit_funnel(b['from'], b['to']),
            'trend': self._cockpit_trend(),
            'can_apply_reorder': self.env.user.has_group('stock.group_stock_manager'),
        }

    @api.model
    def _cockpit_caption(self, count, singular, plural):
        """'1 order …' / '2 orders …': pick the form by count, then fill the number."""
        return (singular if count == 1 else plural) % count

    @api.model
    def _cockpit_cards(self, money, requested):
        def money_card(key, title, part, singular, plural):
            records = self.env[part['model']].sudo().browse(part['ids'])
            return {
                'key': key, 'title': title, 'value': part['value'],
                'display': self._fmcg_rp(part['value']),
                'caption': self._cockpit_caption(len(part['ids']), singular, plural),
                'model': part['model'],
                'ids': part['ids'], 'avatars': self._initials(records.partner_id.mapped('name')),
            }

        # shortcut: one search over all templates per load; fine at demo scale
        alerts = self.env['product.template'].sudo().search([('fmcg_stock_alert', '=', True)])
        corrections = self.env['product.supplierinfo'].sudo().search_count(
            [('fmcg_delivery_count', '>', 0)])
        vendors = [t._fmcg_main_seller().partner_id.name for t in alerts]
        return [
            money_card('margin', _("Margin gap blocked"), money['margin_gap'],
                       _("%d order below the margin floor"), _("%d orders below the margin floor")),
            money_card('shelf_life', _("Shelf-life SLA holds"), money['shelf_life_avoided'],
                       _("%d delivery held for short shelf life"),
                       _("%d deliveries held for short shelf life")),
            money_card('credit', _("Credit exposure held"), money['credit_held'],
                       _("%d delivery held for credit or overdue"),
                       _("%d deliveries held for credit or overdue")),
            money_card('forecast', _("Forecast spikes blocked"), money['forecast_excess'],
                       _("%d order over the forecast cap"), _("%d orders over the forecast cap")),
            {'key': 'safety', 'title': _("Safety-stock alerts"), 'value': len(alerts),
             'display': str(len(alerts)),
             'caption': self._cockpit_caption(
                 corrections, _("%d lead-time correction from received orders"),
                 _("%d lead-time corrections from received orders")),
             'model': 'product.template', 'ids': alerts.ids, 'avatars': self._initials(vendors)},
            {'key': 'approvals', 'title': _("Approvals queue"), 'value': len(requested),
             'display': str(len(requested)),
             'caption': self._cockpit_caption(
                 len(requested), _("%d override waiting"), _("%d overrides waiting")),
             'model': 'fmcg.sop.exception', 'ids': requested.ids,
             'avatars': self._initials(requested.partner_id.mapped('name'))},
        ]

    @api.model
    def _cockpit_calendar(self):
        start, end = self._cockpit_month_start(), self._cockpit_month_start(1)
        days = {}

        def day_of(naive_utc):
            return self._cockpit_local(naive_utc).strftime('%Y-%m-%d')

        lots = self.env['stock.lot'].sudo().search([
            ('expiration_date', '>=', start), ('expiration_date', '<', end),
            ('product_qty', '>', 0)])
        for lot in lots:
            days.setdefault(day_of(lot.expiration_date), {'expiries': [], 'receipts': []})[
                'expiries'].append(lot.id)
        receipts = self.env['stock.picking'].sudo().search([
            ('picking_type_code', '=', 'incoming'), ('state', 'not in', ('done', 'cancel')),
            ('scheduled_date', '>=', start), ('scheduled_date', '<', end)])
        for picking in receipts:
            days.setdefault(day_of(picking.scheduled_date), {'expiries': [], 'receipts': []})[
                'receipts'].append(picking.id)
        return {'month': self._cockpit_local(start + timedelta(days=1)).strftime('%Y-%m'),
                'days': days}

    @api.model
    def _cockpit_funnel(self, date_from, date_to):
        orders = self.env['sale.order'].sudo().search([
            ('create_date', '>=', date_from), ('create_date', '<', date_to),
            ('state', '!=', 'cancel')])
        Exc = self.sudo()
        open_so = Exc.search([
            ('state', 'in', OPEN_STATES), ('res_model', '=', 'sale.order'),
            ('res_id', 'in', orders.ids), ('rule', 'in', ('margin', 'zero_cost', 'forecast'))])
        blocked_orders = set(open_so.mapped('res_id'))
        stage2 = orders.filtered(lambda o: o.id not in blocked_orders)
        pickings = stage2.picking_ids
        open_pick = Exc.search([
            ('state', 'in', OPEN_STATES), ('res_model', '=', 'stock.picking'),
            ('res_id', 'in', pickings.ids), ('rule', 'in', ('overdue', 'credit', 'shelf_life'))])
        held = set(open_pick.mapped('res_id'))
        stage3 = stage2.filtered(
            lambda o: o.state == 'sale' and not held.intersection(o.picking_ids.ids))

        def delivered(order):
            outs = order.picking_ids.filtered(
                lambda p: p.location_dest_id.usage == 'customer' and p.state != 'cancel')
            return bool(outs) and all(p.state == 'done' for p in outs)

        stage4 = stage3.filtered(delivered)
        return [{'stage': key, 'count': len(so), 'value': sum(so.mapped('amount_untaxed')),
                 'ids': so.ids}
                for key, so in (('quotations', orders), ('margin_cleared', stage2),
                                ('credit_cleared', stage3), ('delivered', stage4))]

    @api.model
    def _cockpit_trend(self):
        first = self._cockpit_month_start(1 - TREND_MONTHS)
        months = [self._cockpit_local(self._cockpit_month_start(i - TREND_MONTHS + 1)
                                      + timedelta(days=1)).strftime('%Y-%m')
                  for i in range(TREND_MONTHS)]
        trend = {m: dict.fromkeys(RULES, 0) for m in months}
        for row in self.sudo().search([('create_date', '>=', first)]):
            key = self._cockpit_local(row.create_date).strftime('%Y-%m')
            if key in trend:
                trend[key][row.rule] += 1
        return [{'month': m, 'counts': trend[m]} for m in months]
