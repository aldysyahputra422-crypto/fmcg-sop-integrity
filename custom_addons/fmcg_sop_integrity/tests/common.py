from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class FmcgCommon(TransactionCase):

    @classmethod
    def _create_user(cls, login, group_xmlids):
        group_ids = [cls.env.ref(x).id for x in ('base.group_user', *group_xmlids)]
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': login,
            'login': login,
            'email': '%s@example.com' % login,
            'groups_id': [(6, 0, group_ids)],
        })

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # TransactionCase does not enter test mode on its own. Without it,
        # registry.cursor() opens a real, separate connection that cannot see
        # the test data and would commit rows for real. Test mode makes it a
        # TestCursor over the test transaction (as HttpCase does).
        cls.registry.enter_test_mode(cls.cr)
        cls.addClassCleanup(cls.registry.leave_test_mode)
        cls.uom_unit = cls.env.ref('uom.product_uom_unit')
        cls.uom_dozen = cls.env.ref('uom.product_uom_dozen')

        cls.salesman = cls._create_user('fmcg_salesman', ['sales_team.group_sale_salesman'])
        cls.sale_manager = cls._create_user('fmcg_sale_manager', ['sales_team.group_sale_manager'])
        cls.sale_manager2 = cls._create_user('fmcg_sale_manager2', ['sales_team.group_sale_manager'])
        cls.accountant = cls._create_user('fmcg_accountant', ['account.group_account_manager'])
        cls.stock_user = cls._create_user('fmcg_stock_user', ['stock.group_stock_user'])

        cls.product_uht = cls.env['product.product'].create({
            'name': 'UHT Milk 1L',
            'type': 'consu',
            'is_storable': True,
            'tracking': 'lot',
            'use_expiration_date': True,
            'uom_id': cls.uom_unit.id,
            'uom_po_id': cls.uom_unit.id,
            'standard_price': 3000,
            'list_price': 4000,
            'fmcg_forecast_cap': 100,
        })
        cls.customer_mt = cls.env['res.partner'].create({
            'name': 'Modern Trade Customer',
            'is_company': True,
            'fmcg_min_shelf_life_days': 30,
        })
        cls.customer_mt_branch = cls.env['res.partner'].create({
            'name': 'Modern Trade Branch',
            'parent_id': cls.customer_mt.id,
            'type': 'contact',
        })
        cls.vendor = cls.env['res.partner'].create({'name': 'Dairy Vendor', 'is_company': True})
        cls.seller = cls.env['product.supplierinfo'].create({
            'partner_id': cls.vendor.id,
            'product_tmpl_id': cls.product_uht.product_tmpl_id.id,
            'price': 3000,
            'delay': 7,
        })

    def _assert_blocked(self, func):
        """Call func, fail unless it raises UserError; return the message (no savepoint)."""
        try:
            func()
        except UserError as e:
            return str(e.args[0])
        self.fail("Expected a UserError block, but the action succeeded.")

    def _exceptions(self, record):
        # rows are written through another Env: drop stale cached values
        self.env.invalidate_all()
        return self.env['fmcg.sop.exception'].sudo().search([
            ('res_model', '=', record._name), ('res_id', '=', record.id)])
