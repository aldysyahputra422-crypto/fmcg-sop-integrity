from odoo import fields, models
from odoo.tools import float_round


class ProductSupplierinfo(models.Model):
    _inherit = 'product.supplierinfo'

    fmcg_actual_lead_time = fields.Float(
        string="Actual Lead Time (days)", digits=(16, 2), readonly=True, copy=False,
        help="Running mean of days between PO confirmation and receipt.")
    fmcg_delivery_count = fields.Integer(
        string="Receipts Measured", readonly=True, copy=False)
    fmcg_lead_time_variance = fields.Float(
        string="Lead Time Variance", digits=(16, 2), readonly=True, copy=False,
        help="Sample variance of the measured lead times (days squared).")

    def _fmcg_register_lead_time(self, days):
        """Fold one measured lead time into the running mean/variance (Welford)
        and keep the native vendor delay in line with reality."""
        for seller in self:
            n0 = seller.fmcg_delivery_count
            m0 = seller.fmcg_actual_lead_time
            m2 = seller.fmcg_lead_time_variance * (n0 - 1) if n0 > 1 else 0.0
            n = n0 + 1
            mean = m0 + (days - m0) / n
            m2 += (days - m0) * (days - mean)
            seller.write({
                'fmcg_delivery_count': n,
                'fmcg_actual_lead_time': mean,
                'fmcg_lead_time_variance': m2 / (n - 1) if n > 1 else 0.0,
                'delay': int(float_round(mean, precision_digits=0)),
            })
