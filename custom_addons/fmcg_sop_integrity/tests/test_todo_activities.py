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
            self.assertEqual(t.date_deadline, self._today() + timedelta(days=2))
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
        n = len(self._todos(row))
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
