from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    fmcg_max_overdue_days = fields.Integer(string="Max Overdue Days", default=14)
    fmcg_min_shelf_life_days = fields.Integer(string="Min Shelf Life (days)", default=30)
