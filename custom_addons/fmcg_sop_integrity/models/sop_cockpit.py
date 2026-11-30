from datetime import datetime, time, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .sop_exception import OPEN_STATES

NEAR_EXPIRY_DAYS = 30
TREND_MONTHS = 6
RULES = ('margin', 'zero_cost', 'forecast', 'overdue', 'credit', 'shelf_life')
# same groups as the cockpit menu
COCKPIT_GROUPS = ('sales_team.group_sale_salesman', 'stock.group_stock_user',
                  'account.group_account_invoice')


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
    def _cockpit_check_user(self):
        """Cockpit and Copilot entry points: the menu's groups only, also over RPC."""
        if self.env.su:
            return
        if not any(self.env.user.has_group(g) for g in COCKPIT_GROUPS):
            raise AccessError(_("The S&OP cockpit is open to sales, inventory and "
                                "accounting users only."))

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
    def _cockpit_latest(self, rows, key):
        """Latest row per key (a document, or a document and product): a register row that is
        rejected and then blocked again must not count the same money twice."""
        latest = {}
        for row in rows.sorted('id'):
            latest[key(row)] = row
        return self.browse([r.id for r in latest.values()])

    @api.model
    def _cockpit_money(self, date_from, date_to):
        """Rupiah protected in [date_from, date_to) plus working capital at risk now.
        Each part sums `amount_at_block`, the value the guard put on the block when it fired,
        over the rows created in the period that were not approved (an approved override is a
        risk the business accepted, not money protected). Read with sudo (aggregate,
        read-only) so sales users can see the cockpit."""
        rows = self.sudo().search([
            ('create_date', '>=', date_from), ('create_date', '<', date_to),
            ('state', '!=', 'approved')])
        Order = self.env['sale.order'].sudo()
        Picking = self.env['stock.picking'].sudo()

        def docs(model, selected):
            return model.browse(sorted(set(selected.mapped('res_id')))).exists()

        def amount(selected, key):
            return sum(self.sudo()._cockpit_latest(selected, key).mapped('amount_at_block'))

        # margin gap: how far below the 8% target the orders sat when they were blocked
        margin_rows = rows.filtered(
            lambda r: r.rule in ('margin', 'zero_cost') and r.res_model == 'sale.order')
        orders = docs(Order, margin_rows)
        margin_gap = amount(margin_rows.filtered(lambda r: r.res_id in orders.ids),
                            lambda r: r.res_id)

        # forecast: units over the cap at cost
        forecast_rows = rows.filtered(
            lambda r: r.rule == 'forecast' and r.res_model == 'sale.order' and r.product_id)
        forecast_orders = docs(Order, forecast_rows)
        forecast_excess = amount(forecast_rows.filtered(lambda r: r.res_id in forecast_orders.ids),
                                 lambda r: (r.res_id, r.product_id.id))

        # credit held: deliveries still held (not done or cancelled) for overdue or credit
        credit_rows = rows.filtered(
            lambda r: r.rule in ('overdue', 'credit') and r.res_model == 'stock.picking')
        held = docs(Picking, credit_rows).filtered(lambda p: p.state not in ('done', 'cancel'))
        credit_held = amount(credit_rows.filtered(lambda r: r.res_id in held.ids),
                             lambda r: r.res_id)

        # shelf life: short-dated lines at cost
        shelf_rows = rows.filtered(
            lambda r: r.rule == 'shelf_life' and r.res_model == 'stock.picking')
        avoided_picks = docs(Picking, shelf_rows)
        shelf_value = amount(shelf_rows.filtered(lambda r: r.res_id in avoided_picks.ids),
                             lambda r: (r.res_id, r.product_id.id))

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
    def cockpit_data(self, period='month', calendar_month=None):
        """Cockpit payload. `calendar_month` ('YYYY-MM', user timezone) only moves the calendar
        block; it defaults to the current month."""
        self._cockpit_check_user()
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
            'calendar': self._cockpit_calendar(calendar_month),
            'funnel': self._cockpit_funnel(b['from'], b['to']),
            'trend': self._cockpit_trend(),
            'can_apply_reorder': self.env.user.has_group('stock.group_stock_manager'),
        }

    @api.model
    def _cockpit_caption(self, count, singular, plural):
        """'1 order …' / '2 orders …': pick the form by count, then fill the number."""
        return (singular if count == 1 else plural) % count

    @api.model
    def _approvals_caption(self, requested):
        caption = self._cockpit_caption(
            len(requested), _("%d override waiting"), _("%d overrides waiting"))
        todos = len(requested._fmcg_open_todos())
        if todos:
            caption += " \u00b7 " + self._cockpit_caption(
                todos, _("%d to-do assigned"), _("%d to-dos assigned"))
        return caption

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
             'caption': self._approvals_caption(requested),
             'model': 'fmcg.sop.exception', 'ids': requested.ids,
             'avatars': self._initials(requested.partner_id.mapped('name'))},
        ]

    @api.model
    def _cockpit_month_bounds(self, month=None):
        """Naive UTC (start, end) of the user's calendar month 'YYYY-MM'; the current month
        when `month` is empty or malformed."""
        try:
            year, mon = (int(x) for x in (month or '').split('-'))
            first = datetime(year, mon, 1)
        except ValueError:
            return self._cockpit_month_start(), self._cockpit_month_start(1)
        return (self._cockpit_utc(first),
                self._cockpit_utc(first + relativedelta(months=1)))

    @api.model
    def _cockpit_calendar(self, month=None):
        start, end = self._cockpit_month_bounds(month)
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
        # an open row only holds an order that is still a quotation: once it is re-priced and
        # confirmed, the register row stays open but the order went through
        blocked_orders = set(orders.browse(open_so.mapped('res_id')).filtered(
            lambda o: o.state in ('draft', 'sent')).ids)
        stage2 = orders.filtered(lambda o: o.id not in blocked_orders)
        pickings = stage2.picking_ids
        open_pick = Exc.search([
            ('state', 'in', OPEN_STATES), ('res_model', '=', 'stock.picking'),
            ('res_id', 'in', pickings.ids), ('rule', 'in', ('overdue', 'credit', 'shelf_life'))])
        # likewise a delivery is only held while it is not done or cancelled
        held = set(pickings.browse(open_pick.mapped('res_id')).filtered(
            lambda p: p.state not in ('done', 'cancel')).ids)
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


class FmcgSopExceptionBackfill(models.Model):
    _inherit = 'fmcg.sop.exception'

    @api.model
    def _fmcg_backfill_amounts(self):
        """One-off: value register rows written before `amount_at_block` existed, with the
        guards' own formulas on the documents as they are now (the best value left).
        Rows that already carry an amount are left alone. Returns the number of rows set."""
        rows = self.sudo().search([('amount_at_block', '=', 0)])
        done = 0
        for row in rows:
            doc = self.env[row.res_model].sudo().browse(row.res_id).exists() \
                if row.res_model in ('sale.order', 'stock.picking') else None
            if not doc:
                continue
            if row.rule in ('margin', 'zero_cost'):
                value = doc._fmcg_margin_gap_amount()
            elif row.rule == 'forecast':
                value = max(0.0, row.measured_value - row.threshold) * \
                    row.product_id.standard_price
            elif row.rule in ('overdue', 'credit'):
                value = doc._fmcg_held_value()
            else:  # shelf_life: the short-dated lines of the row's product
                customer = doc.partner_id.commercial_partner_id.sudo()
                value = sum(f['amount'] for f in doc._fmcg_shelf_life_failures(customer)
                            if f['product_id'] == row.product_id.id)
            if value:
                row.amount_at_block = value
                done += 1
        return done


# ---- demo history (cockpit demo database only) -----------------------------------------

DEMO_HISTORY_PARAM = 'fmcg_sop_integrity.demo_history_done'
# separate marker: the trend history can be added to a database generated before it existed
DEMO_TREND_PARAM = 'fmcg_sop_integrity.demo_trend_done'
# Blocked attempts per earlier month (offset from the current month), oldest first:
# ('margin', units) = yogurt quoted at cost + 4%; ('forecast', units) = UHT above 150% of the
# 500 cap (limit 750), quoted to a customer with no other UHT order, so the guard's month
# total is the quotation alone, as it would have been in the earlier month.
DEMO_TREND_PLAN = (
    (-5, (('margin', 24),)),
    (-4, (('margin', 36), ('forecast', 760))),
    (-3, (('forecast', 770), ('margin', 30), ('margin', 48))),
    (-2, (('margin', 20), ('forecast', 765))),
    (-1, (('forecast', 772), ('margin', 40), ('forecast', 758))),
)
DEMO_HISTORY_WEEKS = 12
# Weekly units per demo product, oldest week first. Deterministic, varied (sigma > 0), and
# <= 5 orders x max < the monthly forecast cap of the product (500 / 300 / 400).
DEMO_WEEKLY_QTY = {
    'demo_product_uht': [78, 92, 85, 70, 95, 88, 74, 90, 82, 68, 94, 86],
    'demo_product_yogurt': [44, 52, 38, 55, 47, 41, 53, 36, 50, 45, 40, 54],
    'demo_product_icecream': [62, 75, 58, 78, 66, 54, 72, 60, 77, 64, 70, 56],
}
# Healthy units that must still be on hand after the history (before the final count).
DEMO_REMAINING = {'demo_product_uht': 1200, 'demo_product_yogurt': 400,
                  'demo_product_icecream': 160}
DEMO_LOTS = {'demo_product_uht': 'demo_lot_uht_ok', 'demo_product_yogurt': 'demo_lot_yogurt_ok',
             'demo_product_icecream': 'demo_lot_icecream_ok'}


class FmcgSopDemoHistory(models.Model):
    _inherit = 'fmcg.sop.exception'

    @api.model
    def _demo_ref(self, xmlid):
        return self.env.ref('fmcg_sop_integrity.%s' % xmlid, raise_if_not_found=False)

    @api.model
    def _demo_base(self):
        """10:00 on today's date in the demo salesperson's timezone, as naive UTC."""
        user = self._demo_ref('demo_user_sales')
        tz = pytz.timezone((user and user.tz) or 'Asia/Jakarta')
        today = pytz.utc.localize(fields.Datetime.now()).astimezone(tz).date()
        local = tz.localize(datetime.combine(today, time(10, 0)))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def _demo_set_stock(self, product, lot, quantity):
        """Physical count of one lot in the main stock location (inventory adjustment)."""
        quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product.id, 'lot_id': lot.id, 'inventory_quantity': quantity,
            'location_id': self.env.ref('stock.stock_location_stock').id})
        quant.action_apply_inventory()

    @api.model
    def _demo_lot_qty(self, lot):
        return sum(self.env['stock.quant'].search([
            ('lot_id', '=', lot.id), ('location_id.usage', '=', 'internal')]).mapped('quantity'))

    @api.model
    def _demo_backdate(self, order, when):
        """Demo-only: move an order and its deliveries to `when` (naive UTC).
        create_date is not writable through the ORM and the cockpit funnel counts orders by
        create_date, so the history is back-dated in SQL; production code is untouched."""
        self.env.flush_all()
        cr = self.env.cr
        pickings = order.picking_ids
        moves = pickings.move_ids
        cr.execute("UPDATE sale_order SET date_order=%s, create_date=%s WHERE id=%s",
                   (when, when, order.id))
        cr.execute("UPDATE sale_order_line SET create_date=%s WHERE order_id=%s",
                   (when, order.id))
        if pickings:
            cr.execute(
                "UPDATE stock_picking SET scheduled_date=%s, date_done=%s, create_date=%s "
                "WHERE id IN %s AND state='done'", (when, when, when, tuple(pickings.ids)))
            cr.execute("UPDATE stock_move SET date=%s, create_date=%s WHERE id IN %s",
                       (when, when, tuple(moves.ids)))
            cr.execute("UPDATE stock_move_line SET date=%s, create_date=%s "
                       "WHERE move_id IN %s", (when, when, tuple(moves.ids)))
        self.env.invalidate_all()

    @api.model
    def _demo_history_orders(self, customer, products):
        """12 weekly sale orders to the demo customer, delivered from healthy lots."""
        Order = self.env['sale.order'].with_context(tracking_disable=True)
        base = self._demo_base()
        stock = self.env.ref('stock.stock_location_stock')
        out = self.env.ref('stock.stock_location_customers')
        for week in range(DEMO_HISTORY_WEEKS):
            when = base - timedelta(days=7 * (DEMO_HISTORY_WEEKS - week) - 1)
            order = Order.create({
                'partner_id': customer.id,
                'user_id': (self._demo_ref('demo_user_sales') or self.env.user).id,
                'order_line': [Command.create({
                    'product_id': product.id,
                    'product_uom_qty': DEMO_WEEKLY_QTY[key][week],
                    'price_unit': product.list_price}) for key, product in products.items()],
            })
            order.action_confirm()
            picking = order.picking_ids
            # lots are set explicitly so FEFO never picks the near-expiry yogurt lot
            picking.do_unreserve()
            for move in picking.move_ids:
                lot = self._demo_ref(DEMO_LOTS[next(
                    k for k, p in products.items() if p == move.product_id)])
                self.env['stock.move.line'].create({
                    'move_id': move.id, 'picking_id': picking.id,
                    'product_id': move.product_id.id, 'lot_id': lot.id,
                    'quantity': move.product_uom_qty, 'picked': True,
                    'location_id': stock.id, 'location_dest_id': out.id})
            picking.with_context(skip_backorder=True).button_validate()
            if picking.state != 'done':
                raise UserError(_("Demo history: delivery %s was not completed.", picking.name))
            self._demo_backdate(order, when)

    @api.model
    def _demo_history_open_order(self, products):
        """One confirmed order whose delivery is still ready: shows the funnel tapering."""
        customer = self._demo_ref('demo_customer_minimarket')
        lines = [Command.create({
            'product_id': products[key].id, 'product_uom_qty': qty,
            'price_unit': products[key].list_price})
            for key, qty in (('demo_product_uht', 60), ('demo_product_icecream', 40))]
        order = self.env['sale.order'].with_context(tracking_disable=True).create({
            'partner_id': customer.id, 'user_id': self._demo_ref('demo_user_sales').id,
            'order_line': lines})
        order.action_confirm()
        order.picking_ids.action_assign()

    @api.model
    def _demo_history_incoming(self, products):
        """Two confirmed purchase orders (receipts due in 3 and 12 days) and one lot that
        expires in 18 days, so the calendar shows both kinds of dots."""
        base = self._demo_base()
        plans = (('demo_vendor_kud', 'demo_product_uht', 600, 3),
                 ('demo_vendor_kemasan', 'demo_product_icecream', 800, 12))
        for vendor_key, product_key, qty, days in plans:
            product = products[product_key]
            seller = product.product_tmpl_id.seller_ids[:1]
            po = self.env['purchase.order'].with_context(tracking_disable=True).create({
                'partner_id': self._demo_ref(vendor_key).id,
                'order_line': [Command.create({
                    'product_id': product.id, 'product_qty': qty,
                    'price_unit': seller.price or product.standard_price,
                    'date_planned': base + timedelta(days=days)})],
            })
            po.button_confirm()
        yogurt = products['demo_product_yogurt']
        lot = self.env['stock.lot'].create({
            'name': 'YOG-EXP18', 'product_id': yogurt.id,
            'expiration_date': base + timedelta(days=18)})
        self._demo_set_stock(yogurt, lot, 80)

    @api.model
    def _demo_history_request_override(self):
        """The low-margin demo order, blocked by the real guard, waits for approval."""
        order = self._demo_ref('demo_so_low_margin')
        user = self._demo_ref('demo_user_sales')
        if not order or not user or order.state not in ('draft', 'sent'):
            return
        domain = [('res_model', '=', 'sale.order'), ('res_id', '=', order.id),
                  ('rule', '=', 'margin'), ('state', '=', 'blocked')]
        row = self.sudo().search(domain, limit=1)
        if not row:
            try:  # the guard logs the block itself, on its own cursor
                order.action_confirm()
            except UserError:
                pass
            self.env.invalidate_all()
            row = self.sudo().search(domain, limit=1)
        if row:
            row.with_user(user).action_request_override()

    @api.model
    def _demo_history_stock_alert(self, products):
        """A cycle count leaves ice cream below its reorder point (needs the history first)."""
        product = products['demo_product_icecream']
        lot = self._demo_ref(DEMO_LOTS['demo_product_icecream'])
        self.env.flush_all()
        tmpl = product.product_tmpl_id
        tmpl.invalidate_recordset()
        rop = tmpl.fmcg_reorder_point
        if rop > 0 and tmpl.qty_available >= rop:
            others = tmpl.qty_available - self._demo_lot_qty(lot)
            self._demo_set_stock(product, lot, max(0, int(rop * 0.7) - others))

    @api.model
    def _demo_backdate_rows(self, rows, when):
        """Demo-only, like `_demo_backdate`: move register rows and their chatter to `when`."""
        self.env.flush_all()
        cr = self.env.cr
        cr.execute("UPDATE fmcg_sop_exception SET create_date=%s, last_attempt=%s, "
                   "approved_on=CASE WHEN approved_on IS NULL THEN NULL ELSE %s END "
                   "WHERE id IN %s", (when, when, when + timedelta(days=1), tuple(rows.ids)))
        cr.execute("UPDATE mail_message SET date=%s WHERE model='fmcg.sop.exception' "
                   "AND res_id IN %s", (when, tuple(rows.ids)))
        self.env.invalidate_all()

    @api.model
    def _demo_trend_close(self, rows, sales, manager):
        """The salesperson requests an override, the sales manager rejects it (real flow)."""
        for row in rows:
            row.with_user(sales).action_request_override()
            row.with_user(manager).action_reject()

    @api.model
    def _demo_trend_attempt(self, kind, qty, products, sales, manager):
        """One blocked attempt by the demo salesperson, rejected by the sales manager.
        The block is decided by the sale guard's own rule check (`_fmcg_sop_failures`) and
        written by the register's own writer, in this transaction: the guard's usual
        separate cursor commits rows that this (repeatable-read) transaction cannot see,
        so they could not be requested, rejected and back-dated here."""
        if kind == 'margin':
            product = products['demo_product_yogurt']
            customer = self._demo_ref('demo_customer_minimarket')
            price = round(product.standard_price * 1.04)
        else:
            product = products['demo_product_uht']
            customer = self._demo_ref('demo_customer_grosir')
            price = product.list_price
        order = self.env['sale.order'].with_user(sales).with_context(
            tracking_disable=True).create({
                'partner_id': customer.id, 'user_id': sales.id,
                'order_line': [Command.create({
                    'product_id': product.id, 'product_uom_qty': qty, 'price_unit': price})],
            })
        failures = order._fmcg_sop_failures()
        if not failures:
            raise UserError(_("Demo trend: order %s was not blocked.", order.name))
        self.with_user(sales)._fmcg_write_failures(order, failures)
        rows = self.sudo().search([('res_model', '=', 'sale.order'), ('res_id', '=', order.id)])
        self._demo_trend_close(rows, sales, manager)
        return order.sudo(), rows

    @api.model
    def _demo_history_trend(self, products):
        """Blocked attempts in each of the previous months, so the trend chart has history.
        They go through the real guard and the real request/reject flow, then the order and
        its rows are back-dated into their month (demo-only SQL, as for the deliveries)."""
        sales = self._demo_ref('demo_user_sales')
        manager = self._demo_ref('demo_user_sales_manager')
        if not sales or not manager:
            return
        for offset, attempts in DEMO_TREND_PLAN:
            start = self.with_user(sales)._cockpit_month_start(offset)
            for i, (kind, qty) in enumerate(attempts):
                when = start + timedelta(days=4 + 8 * i, hours=10)  # 5th, 13th, 21st, ~10:00
                order, rows = self._demo_trend_attempt(kind, qty, products, sales, manager)
                self._demo_backdate(order, when)
                if rows:
                    self._demo_backdate_rows(rows, when)

    @api.model
    def _demo_generate_history(self):
        """Believable data for the cockpit demo. Each part runs once per database (marker
        parameters): the month of history, then the trend history of earlier months."""
        params = self.env['ir.config_parameter'].sudo()
        history_done = params.get_param(DEMO_HISTORY_PARAM)
        trend_done = params.get_param(DEMO_TREND_PARAM)
        if history_done and trend_done:
            return False
        customer = self._demo_ref('demo_customer_sumber_rejeki')
        products = {key: self._demo_ref(key) for key in DEMO_WEEKLY_QTY}
        if not customer or not all(products.values()):
            return False  # no demo data in this database
        now = fields.Datetime.to_string(fields.Datetime.now())
        if not history_done:
            # healthy stock first: enough for the history plus what must remain
            for key, product in products.items():
                lot = self._demo_ref(DEMO_LOTS[key])
                needed = sum(DEMO_WEEKLY_QTY[key]) + DEMO_REMAINING[key]
                if self._demo_lot_qty(lot) < needed:
                    self._demo_set_stock(product, lot, needed)
            self._demo_history_orders(customer, products)
            self._demo_history_open_order(products)
            self._demo_history_incoming(products)
            self._demo_history_stock_alert(products)
            self._demo_history_request_override()
            params.set_param(DEMO_HISTORY_PARAM, now)
        if not trend_done:
            self._demo_history_trend(products)
            params.set_param(DEMO_TREND_PARAM, now)
        # rows written before amount_at_block existed (no-op on a fresh database)
        self._fmcg_backfill_amounts()
        return True
