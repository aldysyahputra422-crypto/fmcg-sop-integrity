# Design: Suite-wide theme and connected productivity apps

Status: draft for approval · 2026-11-30 · builds on the cockpit/copilot design (PR #2)

## 1. Intent

The cockpit looks like a premium product, but the moment the demo clicks into Sales, Inventory or
Invoicing it drops back to stock Odoo, and common "ERP suite" features a GM expects (calendar, to-do,
knowledge base, appointments, PDF/Excel reports) are either not installed, Enterprise-only, or broken
on this machine (PDF printing fails: `wkhtmltopdf` is not installed). Goal: the whole system feels like
one designed product, and every extra app visibly serves the S&OP story instead of just being installed.

## 2. Goals / non-goals / anti-goals

**Goals**
- One backend theme applied to **all** apps, in the cockpit's visual language.
- Calendar, To-Do, a knowledge base and an appointment-style schedule that are **connected to S&OP**.
- Working PDF reports (native ones + an S&OP executive report) and one-click CSV export from the cockpit.

**Non-goals**
- Odoo Enterprise apps (Knowledge, Appointments, Studio, Documents, Sign) — not available in Community;
  replaced by small native equivalents below.
- A bespoke bento dashboard per app (the cockpit stays the single bento hub; other apps get the theme).
- Re-designing Odoo's form/list layouts (structure unchanged; only look & feel).

**Anti-goals**
- A theme that hurts usability (contrast below WCAG AA, broken dialogs, unreadable lists).
- Installing apps that do nothing for the story.
- Claiming Enterprise features exist.

## 3. Constraints

- Odoo 18 Community, ~3.4 GB free SSD, 8 GB RAM, DB `fmcg_dev`.
- `wkhtmltopdf` must be installed on the Mac for any PDF (system download — the user's explicit OK is
  required before downloading/installing; installer `.pkg` needs the user's admin password, so the
  user runs it).
- No external fonts/CDN.

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | Global backend theme module | Consistent everywhere, low risk | **Chosen** |
| B | Bento dashboard per app | Most "wow", many times the work, daily screens unchanged | Dropped (cockpit is the hub) |
| C | Install apps without integration | Cheap, adds nothing to the story | Dropped |
| — | Knowledge/Appointments | Enterprise-only | Replaced by native equivalents |

User said "combine as needed"; these are my calls.

## 5. Design

### 5.1 Theme — new addon `fmcg_backend_theme` (depends `web`, `mail`)
- `web._assets_primary_variables`: brand primary `#2563EB`, success/danger/warning from the cockpit
  palette, border-radius base 12px (cards/sheets 20px), font = Odoo's system stack.
- `web.assets_backend` SCSS (scoped to `.o_web_client`):
  - Navbar: obsidian `#18181B`, app name white, menu items as rounded pills on hover/active.
  - Action area background: the cockpit pastel mesh (`#E8EEF5 → #F5F2EB → #DCE6F2`).
  - Form sheet, kanban cards, list table, control panel and dialogs: white surfaces, 20px radius,
    soft shadow, more padding; list header subtle, row hover tint.
  - Buttons: primary royal blue pill-ish (radius 10px), secondary white with border; badges/tags rounded.
  - Status bar and chatter restyled lightly; home menu (app grid) on the same mesh with white app tiles.
- Contrast check: text ≥ 4.5:1 on all surfaces; no change to layout/DOM; uninstalling the addon
  restores stock Odoo.
- Applies to Sales, Inventory, Purchase, Invoicing, Calendar, To-Do, Dashboards, Discuss, Settings.

### 5.2 Calendar (install `calendar`)
- New menu **FMCG S&OP Control → S&OP Calendar** with calendar views (no data copying):
  lot expiries (`stock.lot.expiration_date`, colour by product), incoming receipts
  (`stock.picking.scheduled_date`, incoming), and S&OP meetings (`calendar.event` with tag "S&OP").
- Demo: a recurring monthly "S&OP Review Meeting" (attendees: the 3 demo users).

### 5.3 To-Do (install `project_todo`)
- When an exception is **requested**, schedule a `mail.activity` (type To-Do, "Approve S&OP exception
  <name>") on the register row for every active user of the rule's approver group except the
  requester and the block's creator; deadline = today + 2 days. On approve/reject, mark them done
  (feedback = decision). Activities appear in each approver's activity bell, the To-Do app's
  activity views and on the record.
- Cockpit approvals card caption shows "N to-dos assigned".
- Demo: a few personal To-Do tasks for salesmgr.demo (e.g. "Review forecast caps for Q1").

### 5.4 S&OP Playbook (knowledge base, native)
- Model `fmcg.playbook.article`: name, category (Selection: Policy, SOP, Rule explainer, FAQ),
  `rule` (optional link to a register rule key), body (Html, sanitized by Odoo), `sequence`, `active`,
  mail.thread for comments. (No tag model — category is enough.)
- Views: kanban grouped by category (cards in theme), form with rich text, search.
- Register form: a "Playbook" smart button that opens the article for that rule.
- Copilot: `help` answer ends with "Lihat S&OP Playbook" link; new intent `playbook` ("SOP", "aturan",
  "kebijakan", "playbook") lists articles.
- Demo: 6–8 Indonesian articles (one per rule, approval SOP, segregation of duties, FEFO).
- ACL: all cockpit groups read; sales manager / account manager write.

### 5.5 Distributor visit schedule (appointment-style, native)
- Uses native `calendar.event` with the event type (`calendar.event.type`) "Kunjungan Distributor";
  the customer is an attendee (`partner_ids`) — no new field.
- Menu **Kunjungan Distributor**: calendar + list views filtered to that category; quick create from
  a customer form ("Jadwalkan kunjungan" button).
- Demo: 4 upcoming visits (to the overdue General Trade customer, the Modern Trade chain, the new
  Kediri customer) by sales.demo.

### 5.6 Reports & export
- `wkhtmltopdf` 0.12.6 (patched-qt build for macOS) installed by the user after OK; verified by
  printing a Sales Order and an Invoice.
- QWeb PDF **"S&OP Executive Report"** (A4, themed): period, KPIs, the four Rp-protected parts,
  card summary, funnel table, top 10 open exceptions, near-expiry lots, vendor lead-time table.
  Data from the same `cockpit_data()` (numbers identical to the cockpit).
- Cockpit header buttons: **PDF** (prints the report for the selected period) and **CSV** (downloads
  the period's register rows: name, rule, document, partner, product, amount_at_block, state, dates)
  via a server method returning an `ir.actions.act_url` to an attachment, gated like the cockpit.
- README/DEMO_SCRIPT: show Export from any list (Actions → Export → XLSX/CSV) and the PDF report.

## 6. Left to the builder

Theme lives in its own addon so it can be uninstalled independently; `fmcg_sop_integrity` gains
`calendar` and `project_todo` dependencies. If a rule's approver group has no eligible user, no To-Do is
created (the register row still shows 'requested').


Exact SCSS selectors and spacing, icon choices, article wording, report layout details.

## 7. Calls I made (please check)

- One theme for every app; the cockpit stays the only bento dashboard.
- Knowledge and Appointments replaced by native "S&OP Playbook" and "Kunjungan Distributor".
- Approval requests create To-Do activities for approvers automatically.
- Calendar shows S&OP dates via calendar views (no duplicated events), plus a monthly S&OP meeting.
- PDF needs `wkhtmltopdf`: I will ask before downloading; you run the installer (needs your Mac password).
