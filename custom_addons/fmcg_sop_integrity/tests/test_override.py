from odoo.exceptions import AccessError, UserError

from .common import FmcgCommon


class TestOverride(FmcgCommon):

    def _blocked_so(self, price=3200):
        so = self.env['sale.order'].with_user(self.salesman).create({
            'partner_id': self.customer_mt.id,
            'order_line': [(0, 0, {
                'product_id': self.product_uht.id, 'product_uom_qty': 1,
                'price_unit': price, 'product_uom': self.uom_unit.id})],
        })
        self._assert_blocked(so.action_confirm)
        return so

    def _blocked_row(self, so):
        row = self._exceptions(so)
        self.assertEqual(len(row), 1)
        return row

    def test_salesman_requests_manager_approves_then_confirms(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.salesman).action_request_override()
        self.assertEqual(row.state, 'requested')
        self.assertEqual(row.requested_by, self.salesman)
        row.decision_note = 'Launch promo'
        row.with_user(self.sale_manager).action_approve()
        self.assertEqual(row.state, 'approved')
        self.assertEqual(row.approved_by, self.sale_manager)
        self.assertTrue(row.approved_on)
        self.assertEqual(row.decision_note, 'Launch promo')
        self.assertTrue(so.is_sop_manager_approved)
        so.with_user(self.salesman).action_confirm()
        self.assertEqual(so.state, 'sale')

    def test_self_approval_refused(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.sale_manager).action_request_override()
        with self.assertRaises(UserError) as cm:
            row.with_user(self.sale_manager).action_approve()
        self.assertIn('Requester cannot approve their own exception', str(cm.exception))
        self.assertEqual(row.state, 'requested')
        self.assertFalse(so.is_sop_manager_approved)
        # a different manager can
        row.with_user(self.sale_manager2).action_approve()
        self.assertEqual(row.state, 'approved')

    def test_wrong_group_refused(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.salesman).action_request_override()
        with self.assertRaises(AccessError):
            row.with_user(self.accountant).action_approve()
        with self.assertRaises(AccessError):
            row.with_user(self.accountant).action_reject()
        self.assertEqual(row.state, 'requested')
        self.assertFalse(so.is_sop_manager_approved)

    def test_request_needs_document_write_access(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        plain = self._create_user('fmcg_plain', [])  # stock users may write SOs via sale_stock
        with self.assertRaises(AccessError):
            row.with_user(plain).action_request_override()
        self.assertEqual(row.state, 'blocked')

    def test_shelf_life_not_approvable(self):
        picking = self._delivery(self.customer_mt, self._lot(10))
        self._assert_blocked(lambda: picking.with_user(self.stock_user).button_validate())
        row = self._exceptions(picking)
        self.assertEqual(row.rule, 'shelf_life')
        with self.assertRaises(UserError):
            row.with_user(self.stock_user).action_request_override()
        self.assertEqual(row.state, 'blocked')

    def test_credit_release_by_accountant(self):
        self._invoice(self.customer_mt, 1000, -20)
        picking = self._delivery(self.customer_mt, self._lot(60))
        self._assert_blocked(lambda: picking.with_user(self.stock_user).button_validate())
        row = self._exceptions(picking)
        self.assertEqual(row.rule, 'overdue')
        row.with_user(self.stock_user).action_request_override()
        with self.assertRaises(AccessError):
            row.with_user(self.sale_manager).action_approve()
        row.with_user(self.accountant).action_approve()
        self.assertEqual(row.state, 'approved')
        self.assertTrue(picking.fmcg_credit_released)
        picking.with_user(self.stock_user).button_validate()
        self.assertEqual(picking.state, 'done')

    def test_reject_closes_row(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.salesman).action_request_override()
        row.with_user(self.sale_manager).action_reject()
        self.assertEqual(row.state, 'rejected')
        self.assertEqual(row.approved_by, self.sale_manager)
        self.assertTrue(row.approved_on)
        self.assertEqual(so.state, 'draft')
        self.assertFalse(so.is_sop_manager_approved)
        self.env.flush_all()  # the register is written through another cursor
        self._assert_blocked(so.with_user(self.salesman).action_confirm)
        rows = self._exceptions(so)
        self.assertEqual(len(rows), 2)
        self.assertEqual(sorted(rows.mapped('state')), ['blocked', 'rejected'])

    def test_approve_requires_requested_state(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        with self.assertRaises(UserError):
            row.with_user(self.sale_manager).action_approve()
        with self.assertRaises(UserError):
            row.with_user(self.sale_manager).action_reject()
        self.assertEqual(row.state, 'blocked')

    def test_request_only_from_blocked(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.salesman).action_request_override()
        with self.assertRaises(UserError):
            row.with_user(self.salesman).action_request_override()

    def test_approve_closed_document_refused(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.salesman).action_request_override()
        so.sudo().action_cancel()
        with self.assertRaises(UserError):
            row.with_user(self.sale_manager).action_approve()
        self.assertEqual(row.state, 'requested')

    def test_line_edit_after_request_reblocks_row(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.salesman).action_request_override()
        so.order_line.price_unit = 3100
        self.assertEqual(row.state, 'blocked')
        self.assertFalse(row.requested_by)
        with self.assertRaises(UserError):
            row.with_user(self.sale_manager).action_approve()
        self.assertFalse(so.is_sop_manager_approved)

    def test_rule_model_mismatch_refused(self):
        so = self._blocked_so()
        row = self.env['fmcg.sop.exception'].sudo().create({
            'rule': 'credit', 'res_model': 'sale.order', 'res_id': so.id,
            'state': 'requested', 'requested_by': self.salesman.id})
        with self.assertRaises(UserError):
            row.with_user(self.accountant).action_approve()
        self.assertFalse(so.is_sop_manager_approved)
        row.state = 'blocked'
        with self.assertRaises(UserError):
            row.with_user(self.salesman).action_request_override()

    def test_missing_document_refused(self):
        so = self._blocked_so()
        row = self._blocked_row(so)
        row.with_user(self.salesman).action_request_override()
        so_id = so.id
        so.sudo().unlink()
        self.assertEqual(row.res_id, so_id)
        with self.assertRaises(UserError):
            row.with_user(self.sale_manager).action_approve()
        row.sudo().state = 'blocked'
        with self.assertRaises(UserError):
            row.with_user(self.salesman).action_request_override()

    def test_sibling_rows_released_together(self):
        so = self.env['sale.order'].with_user(self.salesman).create({
            'partner_id': self.customer_mt.id,
            'order_line': [(0, 0, {
                'product_id': self.product_uht.id, 'product_uom_qty': 160,
                'price_unit': 3200, 'product_uom': self.uom_unit.id})],
        })
        self._assert_blocked(so.action_confirm)
        rows = self._exceptions(so)
        self.assertEqual(sorted(rows.mapped('rule')), ['forecast', 'margin'])
        margin = rows.filtered(lambda r: r.rule == 'margin')
        forecast = rows - margin
        margin.with_user(self.salesman).action_request_override()
        margin.with_user(self.sale_manager).action_approve()
        self.assertEqual(forecast.state, 'approved')
        self.assertEqual(forecast.approved_by, self.sale_manager)
        self.assertEqual(forecast.approved_on, margin.approved_on)
        self.assertIn('Released together', ' '.join(forecast.message_ids.mapped('body')))

    def test_creator_of_block_cannot_approve(self):
        so = self.env['sale.order'].with_user(self.sale_manager).create({
            'partner_id': self.customer_mt.id,
            'order_line': [(0, 0, {
                'product_id': self.product_uht.id, 'product_uom_qty': 1,
                'price_unit': 3200, 'product_uom': self.uom_unit.id})],
        })
        self._assert_blocked(so.action_confirm)
        row = self._blocked_row(so)
        self.assertEqual(row.create_uid, self.sale_manager)
        row.with_user(self.sale_manager2).action_request_override()
        with self.assertRaises(UserError):
            row.with_user(self.sale_manager).action_approve()
        self.assertEqual(row.state, 'requested')
        manager3 = self._create_user('fmcg_sale_manager3', ['sales_team.group_sale_manager'])
        row.with_user(manager3).action_approve()
        self.assertEqual(row.state, 'approved')
