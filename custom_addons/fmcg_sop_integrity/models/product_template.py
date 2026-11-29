from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    fmcg_forecast_cap = fields.Float(
        string="Monthly Forecast Cap",
        digits='Product Unit of Measure',
        help="Per customer per calendar month, in product UoM. 0 = no cap.",
    )
