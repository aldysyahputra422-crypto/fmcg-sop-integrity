"""Live demo data replayed from the Kaggle "FMCG Daily Sales Data (2022-2024)" dataset
(Beata Faron, CC0 — itself a synthetic dataset, see README).

`tools/kaggle_prepare.py` aggregates 2024 into data/kaggle/*.csv; this model replays those
12 months through the normal Odoo flows (PO -> receipt -> bill -> payment, SO -> delivery ->
invoice -> payment), so every S&OP guard runs on it. Demo-only: it is never called on install
or update; run it once from `odoo shell` (README). Each month is a resumable step.
"""
import csv
import math
import os
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.modules.module import get_module_resource

SEED_MONTH_PARAM = 'fmcg_sop_integrity.kaggle_seed_month'
SEED_EXTRAS_PARAM = 'fmcg_sop_integrity.kaggle_seed_extras'
SEED_INBOX_PARAM = 'fmcg_sop_integrity.kaggle_seed_inbox'
RP_PER_UNIT = 4000          # dataset price_unit -> Rupiah (assumption, README)
COST_RATIO = 0.76           # standard cost = 76% of the list price (~24% gross margin)
PO_BUFFER = 1.05
OPENING_STOCK_SHARE = 0.5   # opening stock = half of the first month's demand

CATEGORIES = {  # dataset category -> (Indonesian name, size, flavours by SKU order)
    'Milk': ('Susu UHT', '200 ml', ['Full Cream', 'Cokelat', 'Stroberi', 'Low Fat', 'Vanila',
                                    'Kopi', 'Pisang', 'Melon']),
    'Yogurt': ('Yogurt Drink', '150 ml', ['Plain', 'Stroberi', 'Blueberry', 'Leci', 'Mangga',
                                          'Anggur', 'Jeruk', 'Kelapa', 'Markisa', 'Nanas']),
    'ReadyMeal': ('Makanan Siap Saji', '300 g', ['Nasi Goreng', 'Bubur Ayam', 'Rendang Sapi',
                                                 'Soto Ayam', 'Mie Goreng']),
    'Juice': ('Jus Buah', '1 L', ['Jeruk', 'Apel', 'Jambu']),
    'SnackBar': ('Snack Bar', '30 g', ['Cokelat Gandum', 'Kacang Madu', 'Buah Kering',
                                       'Kurma Almond', 'Keju', 'Granola', 'Pisang']),
}
VENDORS = {
    'Milk': ('PT Sumber Susu Lestari', 'Boyolali'),
    'Yogurt': ('PT Kultura Fermentasi Indonesia', 'Pasuruan'),
    'ReadyMeal': ('PT Dapur Pangan Nusantara', 'Bekasi'),
    'Juice': ('PT Segar Buah Tropika', 'Malang'),
    'SnackBar': ('PT Renyah Gandum Sejahtera', 'Tangerang'),
}
REGIONS = {  # dataset region -> (state name, cities of its three customers)
    'PL-North': ('Jawa Timur', ['Surabaya', 'Malang', 'Sidoarjo']),
    'PL-Central': ('Jawa Tengah', ['Semarang', 'Surakarta', 'Magelang']),
    'PL-South': ('Jawa Barat', ['Bandung', 'Bekasi', 'Bogor']),
}
CHANNELS = {  # dataset channel -> (customer tag, name prefixes of its three customers)
    'Retail': ('General Trade', ['UD Sumber Makmur', 'Toko Grosir Sentosa', 'CV Berkah Abadi']),
    'Discount': ('Modern Trade', ['PT Mitra Swalayan', 'PT Ritel Harian', 'PT Mart Keluarga']),
    'E-commerce': ('E-commerce', ['Gerai Online Segar', 'PT Belanja Cepat Digital',
                                  'Toko Daring Sehat']),
}
LATE_PAYERS = {('PL-North', 'Retail', 0), ('PL-South', 'Retail', 1)}
PAY_DAYS = (12, 20, 27)     # days to pay, by customer position in its region x channel


class FmcgKaggleSeed(models.AbstractModel):
    _name = 'fmcg.kaggle.seed'
    _description = 'FMCG demo data from the Kaggle FMCG dataset'

    # ------------------------------------------------------------------ data files
    @api.model
    def _kaggle_read(self, data_dir=None):
        data_dir = data_dir or os.path.dirname(
            get_module_resource('fmcg_sop_integrity', 'data', 'kaggle', 'fmcg_sku.csv'))
        with open(os.path.join(data_dir, 'fmcg_sku.csv'), newline='') as fh:
            skus = list(csv.DictReader(fh))
        with open(os.path.join(data_dir, 'fmcg_monthly.csv'), newline='') as fh:
            monthly = list(csv.DictReader(fh))
        for row in monthly:
            row['month'] = int(row['month'])
            row['units'] = int(row['units'])
            for key in ('price', 'lead_mean', 'lead_std'):
                row[key] = float(row[key])
        return skus, monthly

    @api.model
    def _kaggle_month_start(self, index, count):
        """First day 10:00 (Asia/Jakarta) of month `index` (1..count), last = this month,
        as naive UTC."""
        tz = pytz.timezone('Asia/Jakarta')
        today = pytz.utc.localize(fields.Datetime.now()).astimezone(tz).date()
        first = today.replace(day=1) - relativedelta(months=count - index)
        return tz.localize(datetime.combine(first, time(10, 0))).astimezone(
            pytz.utc).replace(tzinfo=None)

    @api.model
    def _kaggle_clamp(self, when):
        return min(when, fields.Datetime.now() - timedelta(hours=1))

    # ------------------------------------------------------------------ master data
    @api.model
    def _kaggle_partner(self, ref, vals):
        Partner = self.env['res.partner']
        partner = Partner.search([('ref', '=', ref)], limit=1)
        return partner or Partner.create(dict(vals, ref=ref))

    @api.model
    def _kaggle_masters(self, skus, monthly):
        """Vendors, products and customers (idempotent by ref / internal reference)."""
        indonesia = self.env.ref('base.id')
        states = {s.name: s for s in self.env['res.country.state'].search(
            [('country_id', '=', indonesia.id)])}
        term = self.env.ref('account.account_payment_term_30days')
        vendors = {}
        for category, (name, city) in VENDORS.items():
            vendors[category] = self._kaggle_partner('KGL-V-%s' % category.upper(), {
                'name': name, 'is_company': True, 'city': city, 'country_id': indonesia.id,
                'supplier_rank': 1, 'property_supplier_payment_term_id': term.id})

        lead = defaultdict(list)
        demand = defaultdict(int)
        price = defaultdict(list)
        for row in monthly:
            lead[row['sku']].append(row['lead_mean'])
            price[row['sku']].append(row['price'])
        Category = self.env['product.category']
        parent = Category.search([('name', '=', 'FMCG')], limit=1) or Category.create(
            {'name': 'FMCG'})
        Template = self.env['product.template']
        products = {}
        flavour_index = defaultdict(int)
        for sku in skus:
            category = sku['category']
            label, size, flavours = CATEGORIES[category]
            flavour = flavours[flavour_index[category] % len(flavours)]
            flavour_index[category] += 1
            template = Template.search([('default_code', '=', sku['sku'])], limit=1)
            if not template:
                categ = Category.search([('name', '=', label), ('parent_id', '=', parent.id)],
                                        limit=1) or Category.create(
                    {'name': label, 'parent_id': parent.id})
                list_price = round(sum(price[sku['sku']]) / len(price[sku['sku']])
                                   * RP_PER_UNIT, -2)
                cost = round(list_price * COST_RATIO, -1)
                template = Template.create({
                    'name': '%s %s %s – %s' % (label, flavour, size, sku['brand']),
                    'default_code': sku['sku'],
                    'type': 'consu', 'is_storable': True,
                    'categ_id': categ.id,
                    'list_price': list_price, 'standard_price': cost,
                    'invoice_policy': 'delivery', 'purchase_method': 'receive',
                    'taxes_id': [Command.clear()], 'supplier_taxes_id': [Command.clear()],
                    'description_sale': 'Kaggle SKU %s · %s · %s' % (
                        sku['sku'], sku['brand'], sku['segment']),
                    'seller_ids': [Command.create({
                        'partner_id': vendors[category].id, 'price': cost,
                        'delay': max(1, round(sum(lead[sku['sku']]) / len(lead[sku['sku']])))})],
                })
            products[sku['sku']] = template.product_variant_id

        tags = {}
        for tag_name, _prefixes in CHANNELS.values():
            tags[tag_name] = self.env['res.partner.category'].search(
                [('name', '=', tag_name)], limit=1) or self.env['res.partner.category'].create(
                {'name': tag_name})
        sales = self.env.ref('fmcg_sop_integrity.demo_user_sales', raise_if_not_found=False)
        customers = {}
        for r_index, (region, (state, cities)) in enumerate(REGIONS.items()):
            for c_index, (channel, (tag_name, prefixes)) in enumerate(CHANNELS.items()):
                for i in range(3):
                    customers[(region, channel, i)] = self._kaggle_partner(
                        'KGL-C-%d%d%d' % (r_index + 1, c_index + 1, i + 1), {
                            'name': '%s %s' % (prefixes[i], cities[i]),
                            'is_company': True, 'customer_rank': 1,
                            'city': cities[i], 'state_id': states.get(state, states.get(
                                'Jawa Timur')).id if states else False,
                            'country_id': indonesia.id,
                            'category_id': [Command.set(tags[tag_name].ids)],
                            'property_payment_term_id': term.id,
                            'user_id': sales.id if sales else False,
                        })
        return vendors, products, customers

    @api.model
    def _kaggle_customer_lines(self, monthly, month, skus):
        """{(region, channel, i): {sku: (units, price)}}: each SKU of a region x channel goes
        to one of its three customers (SKU order mod 3), so totals equal the dataset."""
        order = {s['sku']: n for n, s in enumerate(skus)}
        lines = defaultdict(dict)
        for row in monthly:
            if row['month'] != month or row['units'] <= 0 or row['sku'] not in order:
                continue
            key = (row['region'], row['channel'], order[row['sku']] % 3)
            lines[key][row['sku']] = (row['units'], round(row['price'] * RP_PER_UNIT, -2))
        return lines

    @api.model
    def _kaggle_set_caps(self, monthly, skus, products):
        """Forecast cap per product = largest month of any customer / 1.3, so the 1.5x guard
        is live but the dataset itself never trips it."""
        peak = defaultdict(int)
        months = sorted({r['month'] for r in monthly})
        for month in months:
            for per_sku in self._kaggle_customer_lines(monthly, month, skus).values():
                for sku, (units, _price) in per_sku.items():
                    peak[sku] = max(peak[sku], units)
        for sku, product in products.items():
            if peak[sku]:
                product.product_tmpl_id.fmcg_forecast_cap = math.ceil(peak[sku] / 1.3)

    # ------------------------------------------------------------------ flows
    @api.model
    def _kaggle_validate(self, picking):
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
        if picking.state != 'done':
            raise UserError("Kaggle seed: %s was not completed." % picking.name)

    @api.model
    def _kaggle_pay(self, moves, when):
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=moves.ids).create(
            {'payment_date': when})._create_payments()

    @api.model
    def _kaggle_backdate_picking(self, pickings, when):
        if not pickings:
            return
        cr = self.env.cr
        moves = pickings.move_ids
        cr.execute("UPDATE stock_picking SET scheduled_date=%s, date_done=%s, create_date=%s "
                   "WHERE id IN %s AND state='done'", (when, when, when, tuple(pickings.ids)))
        cr.execute("UPDATE stock_move SET date=%s, create_date=%s WHERE id IN %s",
                   (when, when, tuple(moves.ids)))
        cr.execute("UPDATE stock_move_line SET date=%s, create_date=%s WHERE move_id IN %s",
                   (when, when, tuple(moves.ids)))

    @api.model
    def _kaggle_opening_stock(self, monthly, products, when):
        first = min(r['month'] for r in monthly)
        need = defaultdict(int)
        for row in monthly:
            if row['month'] == first:
                need[row['sku']] += row['units']
        stock = self.env.ref('stock.stock_location_stock')
        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        for sku, product in products.items():
            if product.qty_available or not need[sku]:
                continue
            quant = Quant.create({'product_id': product.id, 'location_id': stock.id,
                                  'inventory_quantity': math.ceil(
                                      need[sku] * OPENING_STOCK_SHARE)})
            quant.action_apply_inventory()
            moves = self.env['stock.move'].search(
                [('product_id', '=', product.id), ('is_inventory', '=', True)])
            self.env.flush_all()
            self.env.cr.execute("UPDATE stock_move SET date=%s WHERE id IN %s",
                                (when, tuple(moves.ids)))
            self.env.cr.execute("UPDATE stock_move_line SET date=%s WHERE move_id IN %s",
                                (when, tuple(moves.ids)))

    @api.model
    def _kaggle_purchase(self, monthly, month, start, vendors, products, skus, last):
        category = {s['sku']: s['category'] for s in skus}
        qty = defaultdict(lambda: defaultdict(int))
        leads = defaultdict(list)
        for row in monthly:
            if row['month'] == month and row['sku'] in products:
                qty[category[row['sku']]][row['sku']] += row['units']
                leads[category[row['sku']]].append(row['lead_mean'])
        PO = self.env['purchase.order'].with_context(tracking_disable=True)
        for cat, per_sku in qty.items():
            lead = sum(leads[cat]) / len(leads[cat])
            ordered = self._kaggle_clamp(start - timedelta(days=3))
            received = self._kaggle_clamp(ordered + timedelta(days=lead))
            po = PO.create({
                'partner_id': vendors[cat].id,
                'order_line': [Command.create({
                    'product_id': products[sku].id,
                    'product_qty': math.ceil(units * PO_BUFFER / 12) * 12,
                    'price_unit': products[sku].standard_price,
                }) for sku, units in sorted(per_sku.items())],
            })
            po.button_confirm()
            # measured lead time = dataset delivery days (Welford update on receipt)
            po.date_approve = fields.Datetime.now() - timedelta(days=lead)
            self._kaggle_validate(po.picking_ids)
            po.action_create_invoice()
            bill = po.invoice_ids
            bill.write({'invoice_date': received.date()})
            bill.action_post()
            if not last:
                self._kaggle_pay(bill, (received + timedelta(days=30)).date())
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE purchase_order SET date_order=%s, date_approve=%s, date_planned=%s, "
                "create_date=%s WHERE id=%s", (ordered, ordered, received, ordered, po.id))
            self._kaggle_backdate_picking(po.picking_ids, received)
            self.env.invalidate_all()

    @api.model
    def _kaggle_sales(self, monthly, month, start, customers, products, skus, last):
        Order = self.env['sale.order'].with_context(tracking_disable=True)
        backdate = self.env['fmcg.sop.exception']._demo_backdate
        lines = self._kaggle_customer_lines(monthly, month, skus)
        held = self.env['sale.order']
        for n, (key, customer) in enumerate(sorted(customers.items())):
            per_sku = {s: v for s, v in lines.get(key, {}).items() if s in products}
            if not per_sku:
                continue
            when = self._kaggle_clamp(start + timedelta(days=4 + n % 15, hours=n % 6))
            order = Order.create({
                'partner_id': customer.id,
                'user_id': customer.user_id.id or self.env.user.id,
                'order_line': [Command.create({
                    'product_id': products[sku].id, 'product_uom_qty': units,
                    'price_unit': price}) for sku, (units, price) in sorted(per_sku.items())],
            })
            late = key in LATE_PAYERS
            if last and not late and n % 6 == 0:
                backdate(order, when)           # still a quotation this month
                continue
            order.action_confirm()
            if last and late:
                backdate(order, when)
                held |= order       # delivery attempted after commit (see _kaggle_seed)
                continue
            if last and n % 6 == 1:
                backdate(order, when)           # confirmed, delivery not yet done
                continue
            self._kaggle_validate(order.picking_ids)
            invoice = order._create_invoices()
            invoice.write({'invoice_date': when.date()})
            invoice.action_post()
            unpaid = last or (late and month == max(r['month'] for r in monthly) - 1)
            if not unpaid:
                self._kaggle_pay(invoice, (when + timedelta(days=PAY_DAYS[key[2]])).date())
            backdate(order, when)
        return held

    @api.model
    def _kaggle_attempt_held(self, orders):
        """Validate the late payers' deliveries: the overdue hold blocks them for real and the
        register keeps the row (it is written on its own cursor, so the order must already be
        committed in a shell run)."""
        for picking in orders.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel')):
            try:
                with self.env.cr.savepoint():
                    self._kaggle_validate(picking)
            except UserError:
                pass

    # ------------------------------------------------------------------ entry point
    @api.model
    def _kaggle_seed(self, commit=False, data_dir=None, extras=True):
        """Replay the dataset month by month (resumable). `commit` is for the odoo-shell run
        only: it commits after every month so a long run can be resumed."""
        params = self.env['ir.config_parameter'].sudo()
        skus, monthly = self._kaggle_read(data_dir)
        months = sorted({r['month'] for r in monthly})
        done = int(params.get_param(SEED_MONTH_PARAM, 0))
        vendors, products, customers = self._kaggle_masters(skus, monthly)
        self._kaggle_set_caps(monthly, skus, products)
        if not done:
            self._kaggle_opening_stock(
                monthly, products, self._kaggle_month_start(1, len(months)) - timedelta(days=5))
        for index, month in enumerate(months, start=1):
            if month <= done:
                continue
            start = self._kaggle_month_start(index, len(months))
            last = index == len(months)
            self._kaggle_purchase(monthly, month, start, vendors, products, skus, last)
            held = self._kaggle_sales(monthly, month, start, customers, products, skus, last)
            params.set_param(SEED_MONTH_PARAM, month)
            if commit:
                self.env.cr.commit()  # pylint: disable=invalid-commit
            self._kaggle_attempt_held(held)
        if extras and not params.get_param(SEED_EXTRAS_PARAM):
            self.env['fmcg.kaggle.extras']._extras_seed(products, customers)
            params.set_param(SEED_EXTRAS_PARAM, fields.Datetime.to_string(fields.Datetime.now()))
        if extras and not params.get_param(SEED_INBOX_PARAM):
            self.env['fmcg.kaggle.extras']._extras_inbox()
            params.set_param(SEED_INBOX_PARAM, fields.Datetime.to_string(fields.Datetime.now()))
        if commit:
            self.env.cr.commit()  # pylint: disable=invalid-commit
        return True
