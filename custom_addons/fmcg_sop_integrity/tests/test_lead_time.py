from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .common import FmcgCommon


@tagged('post_install', '-at_install')
class TestLeadTime(FmcgCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product_plain = cls.env['product.product'].create({
            'name': 'Sugar 1kg',
            'type': 'consu',
            'is_storable': True,
            'uom_id': cls.uom_unit.id,
            'uom_po_id': cls.uom_unit.id,
        })
        cls.plain_seller = cls.env['product.supplierinfo'].create({
            'partner_id': cls.vendor.id,
            'product_tmpl_id': cls.product_plain.product_tmpl_id.id,
            'price': 100,
            'delay': 7,
        })

    def _confirmed_po(self, partner, qty=10.0, days_ago=5):
        po = self.env['purchase.order'].create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {
                'product_id': self.product_plain.id,
                'product_qty': qty,
                'price_unit': 100,
            })],
        })
        po.button_confirm()
        po.write({'date_approve': fields.Datetime.now() - timedelta(days=days_ago)})
        self.env.flush_all()
        return po

    def _receive(self, picking, qty):
        picking.move_ids.write({'quantity': qty, 'picked': True})
        return picking.button_validate()

    def test_welford_three_samples(self):
        for d in (4.0, 6.0, 8.0):
            self.seller._fmcg_register_lead_time(d)
        self.assertEqual(self.seller.fmcg_delivery_count, 3)
        self.assertAlmostEqual(self.seller.fmcg_actual_lead_time, 6.0)
        self.assertAlmostEqual(self.seller.fmcg_lead_time_variance, 4.0)
        self.assertEqual(self.seller.delay, 6)

    def test_single_sample_zero_variance(self):
        self.seller._fmcg_register_lead_time(5.0)
        self.assertEqual(self.seller.fmcg_delivery_count, 1)
        self.assertAlmostEqual(self.seller.fmcg_lead_time_variance, 0.0)
        self.assertEqual(self.seller.delay, 5)

    def test_delay_rounds_half_up(self):
        self.seller._fmcg_register_lead_time(6.0)
        self.seller._fmcg_register_lead_time(7.0)
        self.assertAlmostEqual(self.seller.fmcg_actual_lead_time, 6.5)
        self.assertEqual(self.seller.delay, 7)

    def test_receipt_updates_seller(self):
        po = self._confirmed_po(self.vendor)
        self._receive(po.picking_ids, 10)
        self.assertEqual(po.picking_ids.state, 'done')
        self.assertEqual(self.plain_seller.fmcg_delivery_count, 1)
        self.assertAlmostEqual(self.plain_seller.fmcg_actual_lead_time, 5.0, places=1)
        self.assertEqual(self.plain_seller.delay, 5)
        self.assertEqual(self.seller.fmcg_delivery_count, 0)

    def test_backorder_counts_as_sample(self):
        po = self._confirmed_po(self.vendor)
        picking = po.picking_ids
        action = self._receive(picking, 5)
        self.assertEqual(action['res_model'], 'stock.backorder.confirmation')
        wizard = self.env['stock.backorder.confirmation'].with_context(
            **action['context']).create({'pick_ids': [(4, picking.id)]})
        wizard.process()
        self.assertEqual(self.plain_seller.fmcg_delivery_count, 1)
        backorder = po.picking_ids - picking
        self.assertEqual(len(backorder), 1)
        self._receive(backorder, 5)
        self.assertEqual(backorder.state, 'done')
        self.assertEqual(self.plain_seller.fmcg_delivery_count, 2)

    def test_no_seller_row_creates_nothing(self):
        vendor2 = self.env['res.partner'].create({'name': 'Other Vendor'})
        po = self._confirmed_po(vendor2)
        # Odoo itself may add a supplierinfo row on PO confirmation; remove it
        # so the receipt meets a vendor with no row for the product.
        self.env['product.supplierinfo'].search([('partner_id', '=', vendor2.id)]).unlink()
        self._receive(po.picking_ids, 10)
        self.assertEqual(po.picking_ids.state, 'done')
        self.assertFalse(self.env['product.supplierinfo'].search([('partner_id', '=', vendor2.id)]))
