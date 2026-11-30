# Suite Theme & Connected Apps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One backend theme for every Odoo app plus Calendar, To-Do, S&OP Playbook, distributor visits and PDF/CSV reports, all wired to the S&OP controls.

**Architecture:** New addon `fmcg_backend_theme` (SCSS only) restyles the whole backend. `fmcg_sop_integrity` gains `calendar` + `project_todo` dependencies, calendar views over existing dates, To-Do activities on override requests, a small `fmcg.playbook.article` model, distributor visits on native `calendar.event`, and a QWeb "S&OP Executive Report" + CSV export fed by the existing `cockpit_data()`.

**Tech Stack:** Odoo 18 Community, Python 3, SCSS, QWeb reports (wkhtmltopdf), OWL (small cockpit header change).

**Spec:** `docs/superpowers/specs/2026-11-30-fmcg-suite-theme-design.md`

## Global Constraints

- Branch `feat/suite-theme` (stacked on `feat/cockpit-copilot`). Bump `fmcg_sop_integrity` to `18.0.1.2.0`; new addon `custom_addons/fmcg_backend_theme` version `18.0.1.0.0`, license `LGPL-3`, depends `web`, `mail`.
- Run from `/Users/mac/projects/fmcg-erp`: `venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -u fmcg_sop_integrity --test-tags /fmcg_sop_integrity --http-port 8070 --stop-after-init` (theme: `-i fmcg_backend_theme --test-tags /fmcg_backend_theme` first time, `-u` after). Never stop the user's Odoo (:8069) or the controller preview (:8071). One Odoo process at a time.
- Keep `FmcgCommon` (registry test mode) and its helpers; `self.env.flush_all()` before cross-cursor checks.
- Palette: rail/navbar `#18181B`; primary `#2563EB`; teal `#4B8396`; obsidian `#141414`; canary `#FDE047`; alabaster `#F4F4F5`; mesh `#E8EEF5 → #F5F2EB → #DCE6F2`; sheet/card radius `20px`, controls `10–12px`. Text contrast ≥ 4.5:1. No external fonts/CDN/images.
- Theme changes look only: no DOM/layout overrides of Odoo views (no QWeb inheritance in the theme addon).
- Knowledge/Appointments are Enterprise-only: never claim them; the native replacements are named "S&OP Playbook" and "Kunjungan Distributor".
- Copilot stays rule-based, plain-text answers, never "AI".
- Commits conventional, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; stage only `custom_addons/**` and `docs/**`.

## Review Focus

1. **Approver group with no eligible user** (only the requester/creator is in it) → request still succeeds, zero To-Dos, no crash. → Task 3 `test_no_eligible_approver_no_todo`.
2. **Request then re-block** (salesman edits order lines after requesting) → that request's To-Dos are cancelled, not left dangling. → Task 3 `test_reblock_cancels_todos`.
3. **Playbook body with `<script>`/`onerror`** → stored sanitized. → Task 4 `test_article_body_sanitized`.
4. **Empty period report/CSV** → PDF HTML renders with "Tidak ada data" rows; CSV has the header only. → Task 5 `test_report_and_csv_empty_period`.
5. **CSV values with commas, quotes, newlines** (partner names) → valid CSV via `csv` module. → Task 5 `test_csv_escaping`.

---

### Task 1: Backend theme addon

**Files:** Create `custom_addons/fmcg_backend_theme/{__init__.py,__manifest__.py}`, `static/src/scss/primary_variables.scss`, `static/src/scss/backend.scss`, `tests/__init__.py`, `tests/test_theme_assets.py`.

**Interfaces — Produces:** asset entries: `web._assets_primary_variables` → `fmcg_backend_theme/static/src/scss/primary_variables.scss` (prepend), `web.assets_backend` → `fmcg_backend_theme/static/src/scss/backend.scss`.

- [ ] **Step 1: Failing test** `TestThemeAssets(TransactionCase)`: backend bundle CSS compiles with no `css_errors` (same method as `fmcg_sop_integrity/tests/test_cockpit_assets.py`) and the compiled CSS contains the class marker `o_fmcg_theme_marker` (a harmless selector you place in backend.scss) and `#18181b` (navbar colour, lowercase in compiled output).
- [ ] **Step 2: RED** — `-i fmcg_backend_theme --test-tags /fmcg_backend_theme`.
- [ ] **Step 3: Implement** primary variables (`$o-brand-primary`, `$o-brand-odoo`, `$border-radius` family, `$o-webclient-background-color`) and backend.scss: navbar `#18181B` with pill hover/active items; `.o_action_manager` / home menu mesh background; `.o_form_sheet`, `.o_kanban_record`, `.o_list_renderer` table wrapper, `.o_control_panel`, `.modal-content` white, 20px radius, soft shadow; buttons; badges; status bar; chatter. Keep cockpit untouched (it already paints its own background — ensure no double background, `.o_fmcg_cockpit` wins).
- [ ] **Step 4: GREEN** + run `/fmcg_sop_integrity` suite once (theme must not break module tests) — both green, clean logs.
- [ ] **Step 5: Commit** `feat(theme): suite-wide backend theme in the cockpit's visual language`
*Controller after Task 1:* browser check of Sales list/form, Inventory kanban, Invoicing form, a wizard dialog, home menu, cockpit.

---

### Task 2: S&OP Calendar and distributor visits

**Files:** Modify `fmcg_sop_integrity/__manifest__.py` (depends + `calendar`, `project_todo`; version), `views/menu.xml`; create `views/calendar_views.xml`, `data/calendar_data.xml` (event types), extend `data/demo_fmcg.xml`, `tests/test_calendar_visits.py`.

**Interfaces — Produces:** xmlids `fmcg_sop_integrity.event_type_sop_meeting` ("S&OP Review"), `fmcg_sop_integrity.event_type_distributor_visit` ("Kunjungan Distributor") (`calendar.event.type`, noupdate); actions `action_fmcg_calendar_expiries` (stock.lot, calendar on `expiration_date`, domain product `use_expiration_date`), `action_fmcg_calendar_receipts` (stock.picking incoming not done/cancel, calendar on `scheduled_date`), `action_fmcg_sop_meetings` and `action_fmcg_distributor_visits` (calendar.event filtered by the two types, calendar+list+form, default type in context); menus under a new parent "S&OP Calendar"; button `action_fmcg_schedule_visit()` on `res.partner` returning a calendar.event form action prefilled with the type, partner as attendee and the current user.

- [ ] **Step 1: Failing tests**: actions exist with view_mode containing `calendar`; `get_views` works for each (reuse the TestViews pattern incl. `_check_xml`); `res.partner.action_fmcg_schedule_visit()` returns `res_model == 'calendar.event'` with `default_categ_ids` = visit type and partner in `default_partner_ids`; calendar view domain of receipts excludes done pickings.
- [ ] **Step 2: RED.** - [ ] **Step 3: Implement** (calendar views are native `<calendar>` arch; colour by product/partner). Demo: recurring monthly "S&OP Review Meeting" (`recurrency`, rrule monthly, attendees the 3 demo users) and 4 distributor visits in the next 2 weeks by sales.demo (customers: UD Grosir Arjuna, PT Minimarket Nusantara, Toko Sumber Rejeki) and 3 personal To-Do tasks for salesmgr.demo (`project.task` without project, `user_ids`). Apply demo to fmcg_dev via partial `convert_xml_import` (full demo file is not idempotent).
- [ ] **Step 4: GREEN** (dependencies install on `-u`; if not, run `-i calendar,project_todo` once and note it). - [ ] **Step 5: Commit** `feat(calendar): S&OP calendar views, meetings and distributor visits`

---

### Task 3: To-Do activities for approvers

**Files:** Modify `models/sop_exception.py`, `models/sale_order.py` (re-block hook), `models/sop_cockpit.py` (approvals caption); test `tests/test_todo_activities.py`.

**Interfaces — Consumes:** `RULE_GROUPS`, `action_request_override`, `_decide`, sale re-block hook. **Produces:** `fmcg.sop.exception._fmcg_schedule_approver_todos() -> mail.activity`, `_fmcg_close_todos(feedback: str) -> None`, `_fmcg_cancel_todos() -> None`.

- [ ] **Step 1: Failing tests** (`TestTodoActivities(FmcgCommon)`):
```python
def test_request_creates_todo_for_each_approver(self)   # margin row requested by salesman → activities for sale_manager and sale_manager2 (not requester/creator), type mail.mail_activity_data_todo, deadline today+2, summary contains row name
def test_approve_marks_todos_done(self)                 # approve → no open activities on the row; a done message posted
def test_reject_marks_todos_done(self)
def test_no_eligible_approver_no_todo(self)             # group with only requester → 0 activities, request ok
def test_reblock_cancels_todos(self)                    # request, then line edit re-blocks → activities removed
def test_approvals_card_caption_mentions_todos(self)    # cockpit approvals card caption contains "to-do"
```
- [ ] **Step 2: RED.** - [ ] **Step 3: Implement** with `activity_schedule('mail.mail_activity_data_todo', date_deadline=..., summary=..., user_id=...)` under sudo; eligible users = active internal users of the rule's group minus requester and `create_uid`; close via `activity_feedback(['mail.mail_activity_data_todo'], feedback=...)`; cancel via `activity_unlink(...)`.
- [ ] **Step 4: GREEN** + full suite. - [ ] **Step 5: Commit** `feat(register): to-do activities for approvers on override requests`

---

### Task 4: S&OP Playbook

**Files:** Create `models/sop_playbook.py`, `views/playbook_views.xml`, `data/demo_playbook.xml`, `tests/test_playbook.py`; modify `security/ir.model.access.csv`, `views/sop_exception_views.xml` (smart button), `models/sop_copilot.py` (intent + help link), `views/menu.xml`, manifest.

**Interfaces — Produces:** model `fmcg.playbook.article` (`_inherit mail.thread`, `_order sequence, id`): `name` Char req, `category` Selection (`policy` Policy, `sop` SOP, `rule` Rule explainer, `faq` FAQ) default `sop`, `rule` Selection = same keys as the register `rule` field (optional), `body` Html (sanitize default), `sequence` Int, `active` Bool; `fmcg.sop.exception.action_open_playbook()` → act_window on the article(s) with matching `rule` (form if one, list otherwise); Copilot intent `playbook` (phrases: "sop", "aturan", "kebijakan", "playbook", "panduan") answering with ≤5 article names + link; `help` answer ends with a "Lihat S&OP Playbook" link.

- [ ] **Step 1: Failing tests**: create/read as salesman (read only; write → AccessError), sale_manager can write; `test_article_body_sanitized` (body `<p>x</p><script>alert(1)</script><img src=x onerror=alert(1)>` → stored without `script` and `onerror`); smart button opens the rule's article; Copilot `ask("Apa SOP approval?")` → intent `playbook`, link model `fmcg.playbook.article`; quick asks unchanged.
- [ ] **Step 2: RED.** - [ ] **Step 3: Implement** + kanban grouped by category, form with rich text, search; menu "S&OP Playbook". ACL: cockpit groups read; `sales_team.group_sale_manager` and `account.group_account_manager` write/create/unlink. Demo: 8 Indonesian articles (one per rule: margin, zero_cost, forecast, overdue, credit, shelf_life; plus "SOP persetujuan override & pemisahan tugas" and "FEFO & umur simpan Modern Trade"), factual to the module's thresholds; apply to fmcg_dev via partial import.
- [ ] **Step 4: GREEN** + full suite. - [ ] **Step 5: Commit** `feat(playbook): S&OP knowledge base linked to exceptions and copilot`

---

### Task 5: Executive PDF report and CSV export

**Files:** Create `report/executive_report.xml` (report action + QWeb), `tests/test_reports.py`; modify `models/sop_cockpit.py`, `static/src/cockpit/cockpit.{js,xml,scss}` (2 header buttons), manifest.

**Interfaces — Consumes:** `cockpit_data(period)`, `_cockpit_check_user`. **Produces:** report xmlid `fmcg_sop_integrity.action_report_sop_executive` (model `fmcg.sop.exception`, `report_type qweb-pdf`, template `fmcg_sop_integrity.report_sop_executive`, paperformat A4 portrait); `fmcg.sop.exception.action_cockpit_pdf(period='month') -> dict` (report action with `data={'period': period}`; the template calls `cockpit_data(period)` itself via a `_get_report_values` on an `AbstractModel` `report.fmcg_sop_integrity.report_sop_executive`); `action_cockpit_csv(period='month') -> dict` (`ir.actions.act_url` to `/web/content/<attachment_id>?download=true`, attachment `res_model='fmcg.sop.exception'`, name `sop-register-<YYYY-MM>.csv`, mimetype `text/csv`, columns: Reference, Rule, Document, Partner, Product, Amount at block, State, Created, Requested by, Decided by).

- [ ] **Step 1: Failing tests**: `_render_qweb_html` of the report for 'month' contains "S&OP Executive Report", the Rp-protected total string (`_fmcg_rp`) and the funnel stage labels; `test_report_and_csv_empty_period` (patched empty bounds → "Tidak ada data", CSV header only); `test_csv_escaping` (partner name `Toko "A", B\nC` round-trips via `csv.reader`); both actions refuse a plain internal user (AccessError); asset test: cockpit JS contains `action_cockpit_pdf` and `action_cockpit_csv`.
- [ ] **Step 2: RED.** - [ ] **Step 3: Implement**; report styled with the palette (inline CSS in the report template; no web fonts). Cockpit header: two compact buttons "PDF" and "CSV" next to the period toggle (call the methods with the current period and `action.doAction`).
- [ ] **Step 4: GREEN** + full suite. - [ ] **Step 5: Commit** `feat(reports): S&OP executive PDF and CSV export from the cockpit`
*Controller:* ask the user's permission to download the wkhtmltopdf 0.12.6 macOS installer (state file, source, size); the user runs it; then print a Sales Order, an Invoice and the executive report from the browser.

---

### Task 6: Docs, demo script, screenshots

**Files:** Modify `README.md`, `docs/DEMO_SCRIPT.md`, `docs/SECOND_BRAIN.md`; controller adds `docs/img/suite-*.png`.

- [ ] **Step 1:** README: "Suite" section — theme (with before/after note), S&OP Calendar, To-Do flow, S&OP Playbook, Kunjungan Distributor, PDF/CSV + native "Actions → Export"; state plainly that Knowledge/Appointments are Enterprise-only and these are native replacements; installation notes (`-i fmcg_backend_theme`, wkhtmltopdf requirement); test counts from the last run.
- [ ] **Step 2:** DEMO_SCRIPT: add shots — home menu (all apps, admin), approver bell To-Do after a request, Playbook from an exception, S&OP Calendar, PDF report download; keep total ≤ 3:30.
- [ ] **Step 3:** SECOND_BRAIN + Obsidian hub update. - [ ] **Step 4: Commit** `docs: suite theme, connected apps and updated demo script`
