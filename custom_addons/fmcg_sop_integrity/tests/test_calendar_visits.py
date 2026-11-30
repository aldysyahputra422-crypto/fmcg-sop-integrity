from odoo.tools.safe_eval import safe_eval

from .common import FmcgCommon
from .test_views import TestViews

CAL_ACTIONS = [
    'fmcg_sop_integrity.action_fmcg_calendar_expiries',
    'fmcg_sop_integrity.action_fmcg_calendar_receipts',
    'fmcg_sop_integrity.action_fmcg_sop_meetings',
    'fmcg_sop_integrity.action_fmcg_distributor_visits',
]


class TestCalendarVisits(FmcgCommon):

    def test_actions_have_calendar_and_valid_views(self):
        check = TestViews._check_action
        for xmlid in CAL_ACTIONS:
            action = self.env.ref(xmlid)
            self.assertIn('calendar', action.view_mode, xmlid)
            check(self, self.env, xmlid)
            check(self, self.env(user=self.salesman), xmlid)

    def test_visit_and_review_actions_use_plain_calendar_view(self):
        view = self.env.ref('fmcg_sop_integrity.view_fmcg_event_calendar')
        for xmlid in ('fmcg_sop_integrity.action_fmcg_sop_meetings',
                      'fmcg_sop_integrity.action_fmcg_distributor_visits'):
            action = self.env.ref(xmlid)
            for user in (self.env.user, self.salesman):
                views = self.env['calendar.event'].with_user(user).get_views(
                    [(v.view_id.id, v.view_mode) for v in action.view_ids]
                    + [(False, 'list'), (False, 'form')])
                self.assertEqual(views['views']['calendar']['id'], view.id, xmlid)
                self.assertNotIn('attendee_calendar', views['views']['calendar']['arch'])

    def test_event_types_and_filters(self):
        meeting = self.env.ref('fmcg_sop_integrity.event_type_sop_meeting')
        visit = self.env.ref('fmcg_sop_integrity.event_type_distributor_visit')
        self.assertEqual(meeting.name, "S&OP Review")
        self.assertEqual(visit.name, "Kunjungan Distributor")
        act = self.env.ref('fmcg_sop_integrity.action_fmcg_distributor_visits')
        self.assertIn('categ_ids', act.domain)
        self.assertIn('default_categ_ids', act.context)

    def test_schedule_visit_action(self):
        visit = self.env.ref('fmcg_sop_integrity.event_type_distributor_visit')
        user = self.salesman
        action = self.customer_mt.with_user(user).action_fmcg_schedule_visit()
        self.assertEqual(action['res_model'], 'calendar.event')
        ctx = action['context']
        self.assertEqual(ctx['default_categ_ids'], [(6, 0, [visit.id])])
        self.assertEqual(
            ctx['default_partner_ids'], [(6, 0, [self.customer_mt.id, user.partner_id.id])])
        self.assertEqual(ctx['default_name'], "Kunjungan: Modern Trade Customer")
        self.assertEqual(ctx['default_user_id'], user.id)
        self.assertEqual(ctx['default_duration'], 1.0)

    def test_receipts_domain_excludes_done_and_cancel(self):
        act = self.env.ref('fmcg_sop_integrity.action_fmcg_calendar_receipts')
        self.assertIn('done', act.domain)
        self.assertIn('cancel', act.domain)
        pick_in = self.env.ref('stock.picking_type_in')
        make = lambda: self.env['stock.picking'].create({
            'picking_type_id': pick_in.id, 'partner_id': self.vendor.id,
            'location_id': self.suppliers.id, 'location_dest_id': self.stock_location.id})
        draft, cancelled, done = make(), make(), make()
        cancelled.action_cancel()
        done.write({'state': 'done'})
        found = self.env['stock.picking'].search(safe_eval(act.domain))
        self.assertIn(draft, found)
        self.assertNotIn(cancelled, found)
        self.assertNotIn(done, found)

    def test_menu_under_fmcg_root(self):
        root = self.env.ref('fmcg_sop_integrity.menu_fmcg_sop_root')
        parent = self.env.ref('fmcg_sop_integrity.menu_fmcg_calendar')
        self.assertEqual(parent.name, "S&OP Calendar")
        self.assertEqual(parent.parent_id, root)
        self.assertEqual(len(parent.child_id), 4)

    def test_partner_visit_uses_commercial_partner(self):
        action = self.customer_mt_branch.action_fmcg_schedule_visit()
        ctx = action['context']
        self.assertEqual(ctx['default_partner_ids'][0][2][0], self.customer_mt.id)
        self.assertEqual(ctx['default_name'], "Kunjungan: Modern Trade Customer")
        self.assertNotIn('False', ctx['default_name'])

    def test_event_actions_filter_by_type(self):
        Event = self.env['calendar.event']
        meeting = self.env.ref('fmcg_sop_integrity.event_type_sop_meeting')
        visit = self.env.ref('fmcg_sop_integrity.event_type_distributor_visit')
        base = {'start': '2030-01-07 03:00:00', 'stop': '2030-01-07 04:00:00'}
        e_m = Event.create(dict(base, name='T meeting', categ_ids=[(6, 0, [meeting.id])]))
        e_v = Event.create(dict(base, name='T visit', categ_ids=[(6, 0, [visit.id])]))
        e_n = Event.create(dict(base, name='T untyped'))
        got_m = Event.search(safe_eval(self.env.ref('fmcg_sop_integrity.action_fmcg_sop_meetings').domain))
        got_v = Event.search(safe_eval(self.env.ref('fmcg_sop_integrity.action_fmcg_distributor_visits').domain))
        self.assertIn(e_m, got_m)
        self.assertNotIn(e_v, got_m)
        self.assertNotIn(e_n, got_m)
        self.assertIn(e_v, got_v)
        self.assertNotIn(e_m, got_v)
        self.assertNotIn(e_n, got_v)

    def test_finance_user_menus(self):
        finance = self._create_user('fmcg_finance_only', ['account.group_account_invoice'])
        visible = self.env['ir.ui.menu'].with_user(finance)._visible_menu_ids()
        ref = self.env.ref
        self.assertNotIn(ref('fmcg_sop_integrity.menu_fmcg_calendar_receipts').id, visible)
        for name in ('menu_fmcg_calendar', 'menu_fmcg_calendar_expiries',
                     'menu_fmcg_sop_meetings', 'menu_fmcg_distributor_visits'):
            self.assertIn(ref('fmcg_sop_integrity.' + name).id, visible, name)
        fenv = self.env(user=finance)
        for xmlid in CAL_ACTIONS:
            if 'receipts' in xmlid:
                continue
            action = self.env.ref(xmlid)  # act_window records are resolved by the menu, not read by the user
            Model = fenv[action.res_model]
            views = [(v.view_id.id, v.view_mode) for v in action.view_ids]
            views += [(False, t) for t in action.view_mode.split(',') if t not in {m for _i, m in views}]
            Model.get_views(views)
            Model.search_count(safe_eval(action.domain or '[]'))

    def test_demo_sop_meeting_recurrence(self):
        event = self.env.ref('fmcg_sop_integrity.demo_event_sop_review', raise_if_not_found=False)
        if not event:
            self.skipTest("demo data not loaded")
        events = event.recurrence_id.calendar_event_ids.sorted('start')
        self.assertEqual(len(events), 6)
        self.assertEqual(events[0].start.weekday(), 0)
        self.assertEqual(events[0].start.hour, 3)

    def test_visit_button_keyed_on_commercial_partner(self):
        self.customer_mt.customer_rank = 1
        self.assertEqual(self.customer_mt_branch.fmcg_commercial_customer_rank, 1)
        self.assertEqual(self.vendor.fmcg_commercial_customer_rank, 0)
