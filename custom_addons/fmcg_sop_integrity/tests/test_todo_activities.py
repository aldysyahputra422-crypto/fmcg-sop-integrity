from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.fmcg_sop_integrity.models import sop_exception

from .common import FmcgCommon

TODO = 'mail.mail_activity_data_todo'


class TestTodoActivities(FmcgCommon):

    def _requested_row(self, requester=None):
        so = self.env['sale.order'].with_user(self.salesman).create({
            'partner_id': self.customer_mt.id,
            'order_line': [(0, 0, {
                'product_id': self.product_uht.id, 'product_uom_qty': 1,
                'price_unit': 3200, 'product_uom': self.uom_unit.id})],
        })
        self._assert_blocked(so.action_confirm)
        row = self._exceptions(so)
        self.assertEqual(len(row), 1)
        row.with_user(requester or self.salesman).action_request_override()
        return so, row

    def _todos(self, row, done=False):
        self.env.flush_all()
        return self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'fmcg.sop.exception'), ('res_id', '=', row.id)])

    def test_request_creates_todo_for_each_approver(self):
        so, row = self._requested_row()
        todos = self._todos(row)
        users = todos.user_id
        self.assertIn(self.sale_manager, users)
        self.assertIn(self.sale_manager2, users)
        self.assertNotIn(self.salesman, users)
        self.assertNotIn(row.create_uid, users)
        self.assertEqual(len(todos), len(users))
        for t in todos:
            self.assertEqual(t.activity_type_id, self.env.ref(TODO))
            self.assertEqual(t.date_deadline, self._today())
            self.assertIn(row.name, t.summary)
        self.assertTrue(all(u.active and not u.share for u in users))

    def test_approve_marks_todos_done(self):
        so, row = self._requested_row()
        self.assertTrue(self._todos(row))
        row.with_user(self.sale_manager).action_approve()
        self.assertFalse(self._todos(row))
        self.assertTrue(row.message_ids.filtered(
            lambda m: 'Approved by %s' % self.sale_manager.name in (m.body or '')))

    def test_reject_marks_todos_done(self):
        so, row = self._requested_row()
        row.with_user(self.sale_manager).action_reject()
        self.assertFalse(self._todos(row))
        self.assertTrue(row.message_ids.filtered(
            lambda m: 'Rejected by %s' % self.sale_manager.name in (m.body or '')))

    def test_no_eligible_approver_no_todo(self):
        group = self.env['res.groups'].create({'name': 'Only requester'})
        group.users = [(6, 0, self.salesman.ids)]
        self.env['ir.model.data'].create({
            'module': 'fmcg_sop_integrity', 'name': 'test_only_requester_group',
            'model': 'res.groups', 'res_id': group.id})
        with patch.dict(sop_exception.RULE_GROUPS,
                        {'margin': 'fmcg_sop_integrity.test_only_requester_group'}):
            so, row = self._requested_row()
        self.assertEqual(row.state, 'requested')
        self.assertFalse(self._todos(row))

    def test_reblock_cancels_todos(self):
        so, row = self._requested_row()
        self.assertTrue(self._todos(row))
        so.order_line.write({'price_unit': 3300})
        self.env.invalidate_all()
        self.assertEqual(row.state, 'blocked')
        self.assertFalse(self._todos(row))

    def test_approvals_card_caption_mentions_todos(self):
        so, row = self._requested_row()
        self.env.flush_all()
        n = len(self.env['fmcg.sop.exception'].sudo().search(
            [('state', '=', 'requested')])._fmcg_open_todos())
        data = self.env['fmcg.sop.exception'].cockpit_data('month')
        card = [c for c in data['cards'] if c['key'] == 'approvals'][0]
        self.assertIn('to-do', card['caption'])
        self.assertIn('%d to-do' % n, card['caption'])
        self.assertEqual(card['value'], len(data['kpis']['awaiting']['ids']))

    def test_schedule_missing_todos_idempotent(self):
        so, row = self._requested_row()
        n = len(self._todos(row))
        row._fmcg_schedule_missing_todos()
        self.assertEqual(len(self._todos(row)), n)
        self._todos(row).unlink()
        row._fmcg_schedule_missing_todos()
        self.assertEqual(len(self._todos(row)), n)

    def test_manual_todo_ignored(self):
        so, row = self._requested_row()
        n = len(self._todos(row))
        self._todos(row).unlink()
        self.env['mail.activity'].sudo().create({
            'res_model_id': self.env['ir.model']._get_id('fmcg.sop.exception'),
            'res_id': row.id, 'activity_type_id': self.env.ref(TODO).id,
            'user_id': self.sale_manager.id, 'automated': False, 'summary': 'manual'})
        self.assertEqual(len(row._fmcg_open_todos()), 0)
        row._fmcg_schedule_missing_todos()
        self.assertEqual(len(row._fmcg_open_todos()), n)
        self.env.flush_all()
        total = len(self.env['fmcg.sop.exception'].sudo().search(
            [('state', '=', 'requested')])._fmcg_open_todos())
        data = self.env['fmcg.sop.exception'].cockpit_data('month')
        card = [c for c in data['cards'] if c['key'] == 'approvals'][0]
        self.assertIn('%d to-do' % total, card['caption'])  # manual one excluded

    def test_cancel_sale_order_cancels_todos(self):
        so, row = self._requested_row()
        self.assertTrue(self._todos(row))
        so.with_user(self.sale_manager).action_cancel()
        self.assertFalse(self._todos(row))

    def test_cancel_sent_order_keeps_todos_until_wizard_confirmed(self):
        so, row = self._requested_row()
        so.sudo().state = 'sent'
        manager_so = so.with_user(self.sale_manager)
        action = manager_so.action_cancel()
        self.assertEqual(action['res_model'], 'sale.order.cancel')
        self.assertEqual(so.state, 'sent')
        self.assertTrue(self._todos(row))  # wizard opened, nothing cancelled yet
        wizard = self.env['sale.order.cancel'].with_user(self.sale_manager).with_context(
            action['context']).create({'order_id': so.id})
        wizard.action_cancel()
        self.assertEqual(so.state, 'cancel')
        self.assertFalse(self._todos(row))

    def test_confirm_order_cancels_todos(self):
        so, row = self._requested_row()
        self.assertTrue(self._todos(row))
        so.sudo().is_sop_manager_approved = True  # approved past the guard, row itself left requested
        so.with_user(self.sale_manager).action_confirm()
        self.assertEqual(so.state, 'sale')
        self.assertEqual(row.state, 'requested')
        self.assertFalse(self._todos(row))

    def test_validate_picking_cancels_todos(self):
        self.customer_mt.sudo().write({
            'use_partner_credit_limit': True, 'credit_limit': 1_000_000})
        self._invoice(self.customer_mt, 1_500_000, 30)
        picking = self._delivery(self.customer_mt, self._lot(60))
        self._assert_blocked(lambda: picking.with_user(self.stock_user).button_validate())
        row = self._exceptions(picking)
        self.assertEqual(row.rule, 'credit')
        row.with_user(self.stock_user).action_request_override()
        self.assertTrue(self._todos(row))
        picking.sudo().fmcg_credit_released = True  # released after the request
        self.env.flush_all()
        picking.with_user(self.stock_user).button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertFalse(self._todos(row))

    def test_cancel_picking_cancels_todos(self):
        picking = self._delivery(self.customer_mt, self._lot(60))
        row = self.env['fmcg.sop.exception'].sudo().create({
            'rule': 'credit', 'res_model': 'stock.picking', 'res_id': picking.id,
            'partner_id': self.customer_mt.id, 'state': 'blocked'})
        row.with_user(self.stock_user).action_request_override()
        self.assertTrue(self._todos(row))
        picking.action_cancel()
        self.assertFalse(self._todos(row))

    def test_sibling_todos_closed_on_approve(self):
        so, row = self._requested_row()
        sibling = self.env['fmcg.sop.exception'].sudo().create({
            'rule': 'forecast', 'res_model': 'sale.order', 'res_id': so.id,
            'partner_id': self.customer_mt.id, 'product_id': self.product_uht.id})
        sibling.with_user(self.salesman).action_request_override()
        self.assertTrue(self._todos(row) and self._todos(sibling))
        row.with_user(self.sale_manager).action_approve()
        self.assertEqual(sibling.state, 'approved')
        self.assertFalse(self._todos(row))
        self.assertFalse(self._todos(sibling))
