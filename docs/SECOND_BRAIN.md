# SECOND BRAIN — fmcg_sop_integrity

Living log for any agent/model picking this up. Newest first inside each section.

## Milestone status

| Milestone | Status |
|---|---|
| Phase 1 — Design | Approved 2026-11-29 (`docs/superpowers/specs/2026-11-29-fmcg-sop-integrity-design.md`) |
| Plan (`docs/plans/IMPLEMENTATION_PLAN.md`) | Written 2026-11-29, 8 tasks, executed 2026-11-29 |
| Core models: register, sale guard, delivery holds, lead time, override workflow (Tasks 1–5) | Done 2026-11-29, each reviewed clean |
| Views + FMCG S&OP Control menu (Task 6) | Done 2026-11-29 |
| Demo data (Task 7) | Done 2026-11-29, loaded on `fmcg_dev` with `convert_file` (see verified facts) |
| QA, final review and fix wave (Task 8) | Done 2026-11-29: final whole-branch review found 9 must-fix items, all fixed in `e830208`; re-review clean |
| Branch `feat/fmcg-sop-integrity` | Local commits `2c3e875..e830208`; docs committed. **Not pushed** |
| Test suite | `0 failed, 0 error(s) of 68 tests` (run on `e830208`) |
| Push to GitHub | Pending: user must confirm repo name and visibility |
| Browser UAT (UI-01 to UI-06 in `docs/UAT_TEST_CASES.md`) | Not done |
| Verified research citations (DOI/URL) | Done: 8 sources in `docs/RESEARCH_FOUNDATION.md` (4 on 2026-11-29, 4 on 2026-11-30) |
| Cockpit and Copilot plan (`feat/cockpit-copilot`) | Tasks 1-7 done 2026-11-29/30: money and safety-stock engines, Bento cockpit, rule-based Copilot, demo history and calendar navigation, research/demo script/README. 118 tests green. **Not pushed** |
| Suite theme and connected apps plan (`feat/suite-theme`, `docs/plans/SUITE_PLAN.md`) | Tasks 1-6 done 2026-11-30: `fmcg_backend_theme` (T1, `c58b9a4`), S&OP Calendar and Kunjungan Distributor (T2, `7d4d183`), approver To-Do flow (T3, `e3a6390`), S&OP Playbook (T4, `20210b3`), cockpit PDF/CSV (T5, `ffde647`), docs (T6). Each task reviewed. 174 tests in `fmcg_sop_integrity` plus 1 in `fmcg_backend_theme`. **Not pushed.** Real PDF rendering unchecked until wkhtmltopdf is installed |

## Environment facts

- Workspace `/Users/mac/projects/fmcg-erp`; Odoo 18 source in `odoo/` (gitignored), venv in `venv/` (gitignored), `odoo.conf` gitignored (holds `admin_passwd`).
- DB `fmcg_dev`. Port 8069 is held by the user's own Odoo, so tests run on `--http-port 8070`. Only ~3 GB free SSD: keep one DB.
- Install: `venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -i fmcg_sop_integrity --stop-after-init`
- Test: `venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -u fmcg_sop_integrity --test-tags /fmcg_sop_integrity --http-port 8070 --stop-after-init`
- Demo: `fmcg_dev` was created WITHOUT demo data. The demo is loaded once with `odoo.tools.convert.convert_file` in `odoo-bin shell` (command in README). `force_demo` is NOT used (superseded: it fails on this DB, see verified facts). Not idempotent.
- Demo logins: `sales.demo`, `salesmgr.demo`, `finance.demo`, password `demo` (local demo only).
- Git: remote `origin` = https://github.com/aldysyahputra422-crypto/fmcg-sop-integrity (public). PR #1 merged into `main` 2026-11-29 (merge 1a9f3a4); feature branch deleted locally. Work on `main` or new branches from it.
- Commit trailer used for this branch: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (as set in the brief).
- psql: `/Applications/Postgres.app/Contents/Versions/latest/bin/psql`.

## Architecture decisions

- 2026-11-29 — Work on the feature branch in the main checkout, not a worktree: `odoo.conf` `addons_path` is absolute to this checkout.
- 2026-11-29 — **A + B** (inherit native models + `fmcg.sop.exception` register). Register row written on a separate cursor, then `UserError` (Odoo `ir.logging` pattern). Spec: `docs/superpowers/specs/2026-11-29-fmcg-sop-integrity-design.md`.
- 2026-11-29 — Forecast cap is checked per customer (commercial partner), per product, per calendar month in the user's timezone. Cap sits on `product.template` (per-customer caps are a non-goal).
- 2026-11-29 — Forecast domain uses `state = 'sale'` only; the `done` state was dropped (not an Odoo 18 sale state).
- 2026-11-29 — Open-row dedupe key = res_model + res_id + rule + product_id + open state. Zero-cost and forecast emit one row per product, so product is part of identity.
- 2026-11-29 — Reuse native `sale_margin.margin_percent` (fraction) and `res.partner.credit_limit`; add `product_expiry` + `sale_margin` to depends.
- 2026-11-29 — Lead time hooks `_action_done` (covers the backorder wizard). Welford mean/variance; `delay` = mean rounded HALF-UP via `float_round` (Python `round()` is banker's: 6.5 gives 6). Returns excluded.
- 2026-11-29 — Vendor match mirrors Odoo's own supplierinfo selection: partner or commercial partner, received template, variant or template-wide, company or False. Auto-created supplierinfo rows from `purchase_stock` on PO confirm are accepted (native, useful for receiving samples).
- 2026-11-29 — Shelf-life block is hard (no override). Margin, zero-cost and forecast are approvable by Sales Manager; credit and overdue by Accounting Manager. Approver ≠ requester ≠ user whose action was blocked.
- 2026-11-29 — Approve requires an open document (SO draft/sent; picking not done/cancel). Editing an SO's lines or customer after a request sends that request back to Blocked.
- 2026-11-29 — Per-document release: approving one rule releases every open rule of the same group on that document; sibling rows are marked approved with the same approver and date.
- 2026-11-29 — `RULE_MODELS` maps each rule to its document model; a mismatch or a missing document raises `UserError` in request and approve.
- 2026-11-29 — Decision rationale goes to chatter. `fmcg.sop.exception` has `_mail_post_access = 'read'` so read-only approvers can post. `decision_note` stays read-only.
- 2026-11-29 — Holds apply to any picking whose destination is a customer location, not only the outgoing type. Closes the dropship and internal-transfer bypass (final review finding 8). Vendor returns are never held.
- 2026-11-29 — Segregation of duties also refuses the user whose action created the row (`create_uid`). `is_sop_manager_approved` and `fmcg_credit_released` are writable only under `sudo()`, i.e. only via the register approval path. Managers can no longer tick the flag directly (final review finding 9).
- 2026-11-29 — Demo users with simple passwords (`demo`) are local demo data only (final review finding 7).
- 2026-11-29 — Final-review minors 10–19 (raw partner key on sale rules, timezone source, menu groups, empty decision note, threshold refresh, no next step in messages, missing-lot shelf-life row, raw rule key, test tags) are NOT fixed. Listed as known limitations in README.
- 2026-11-29 — Cockpit/Copilot: Copilot is a **rule-based** intent engine (user chose option A over an LLM). It is never called AI. Answers are plain text lines (rendered with `t-esc`, no HTML), each a fixed ORM query.
- 2026-11-29 — Cockpit and Copilot aggregates read with `sudo()`, read-only, so sales users can open the cockpit.
- 2026-11-29 — **Rupiah protected** = margin gap vs the 8% floor (`max(0, 0.08 x untaxed - margin)`) + forecast excess at cost + credit exposure held at SO price + shelf-life avoided at cost. **Working capital at risk** (now) = overdue receivables + near-expiry (30 days) stock at cost. Not a cash conversion cycle.
- 2026-11-29 — Safety stock `SS = z*sqrt(L*sigma_d^2 + dbar^2*sigma_L^2)`, `ROP = dbar*L + SS`; 84-day zero-filled demand window; `z` = 1.65 in `ir.config_parameter fmcg_sop_integrity.service_level_z`. Recommendation only: "Apply to reorder rule" is an explicit stock-manager button.
- 2026-11-30 — Calendar has previous/next month buttons (`cockpit_data(period, calendar_month='YYYY-MM')`); default is the current month, which was empty on the generation day.
- 2026-11-30 — Demo history generator (`_demo_generate_history`) is idempotent per database; dates are relative to the generation day (Asia/Jakarta). Test count: 118.
- 2026-11-30 — Research for the engines: Eppen & Martin 1988, Chopra et al. 2004 (safety stock), Hansen et al. 2023 (perishables with lead-time uncertainty, FEFO), Grosse-Ruyken et al. 2011 (cash conversion cycle). Each opened on its publisher page.
- 2026-11-30 — Suite: theme overrides Odoo primary SCSS variables (`web._assets_primary_variables`, `prepend`) so PDFs and portal also take the brand colours. Ruling: intended, documented, not scoped away. Cost if wrong: customer-facing PDFs change look.
- 2026-11-30 — Suite: no dark-mode support (Community has no toggle). Ruling: documented limitation, no code. Cost if wrong: unreadable if dark mode is enabled later.
- 2026-11-30 — Suite: Copilot playbook keywords go after existing intents; only "playbook" and a `\bsop\b` (not followed by `/` or `-` plus digit) route to the Playbook. Cost: any question with "SOP" goes to the Playbook.
- 2026-11-30 — Suite: Incoming Receipts menu limited to salesman and stock users (no new `stock.picking` ACL for finance). Cost: finance cannot see the receipts calendar.
- 2026-11-30 — Suite: "Jadwalkan kunjungan" button keyed on `commercial_partner_id.customer_rank` via a non-stored related field (dotted paths are invalid in `invisible`). Hidden for customers with no order yet.
- 2026-11-30 — Suite: approver To-Dos for `RULE_GROUPS[rule]` group users (active, not share), minus the requester and the row creator. Admin is a sale manager, so it gets To-Dos too (kept; cost: demo inbox noise). No email (`mail_activity_quick_update`).
- 2026-11-30 — Suite: To-Dos are also cancelled when the document closes (SO confirmed or cancelled, picking done or cancelled), not only on approve, reject or re-block. Cost: two extra hooks.
- 2026-11-30 — Suite: CSV export is a per-user private `ir.attachment` (res_id 0, create_uid = requester, no controller); the previous `sop-register-*` attachment of that user is deleted first (no cron). Cost: only the latest export per user is kept. Text cells are formula-neutralised.
- 2026-11-29 — Process: audit on Opus merged into the final whole-branch review (one review, one fix wave). Docs written separately.

## Verified Odoo 18 facts (from local source and fmcg_dev)

- `FmcgCommon` uses `registry.enter_test_mode(cls.cr)` (`tests/common.py:27`): the separate cursor becomes a `TestCursor` on the same transaction, so its rows are visible in tests.
- `TransactionCase.assertRaises` wraps a savepoint and rolls it back, so register rows written through the same cursor vanish inside it. Tests use `_assert_blocked()` (try/except) and assert the row afterwards.
- Live check (Task 7, real non-test DB): all four demo blocks fire, and their register rows survive the real rollback (committed on the separate cursor).
- `odoo.modules.loading.force_demo(env)` on `fmcg_dev` FAILS: it loads demo for all 75 installed modules, and native `sale_pdf_quote_builder` raises `ForeignKeyViolation` on `product_document_sale_pdf_form_field_rel` (`product_document_id=3` missing). Not patched; not uninstalled.
- A module demo flag set on `fmcg_sop_integrity` alone does not work: `should_have_demo` requires every parent module to have `dbdemo`.
- `odoo.tools.convert.convert_file(env, 'fmcg_sop_integrity', 'data/demo_fmcg.xml', {}, mode='init', noupdate=True, kind='demo')` loads only this module's demo. A second run is not idempotent (`stock.quant` editing restricted).
- Native `sale_order_personal_rule` (`odoo/addons/sale/security/ir_rules.xml:44`): salesman sees orders where `user_id` is self or empty. Demo SOs S00790/S00791 have `user_id` = `__system__` (checked in `fmcg_dev`), so `sales.demo` cannot see or request them until a salesperson is set. Not fixed in the demo file.
- `sale.order._compute_user_id` sets the salesman from the partner, or from the current user when that user is a salesman.
- `sale.order(.line).margin_percent`: stored, fraction, line margin uses UoM-converted `purchase_price`.
- `res.partner.credit` / `credit_limit`: groups `account.group_account_invoice,account.group_account_readonly` → warehouse users need `sudo()` to read.
- `stock.lot.expiration_date`: Datetime (product_expiry). `purchase.order.date_approve`: Datetime. `product.supplierinfo.delay`: Integer.
- Odoo 18 goods are `type = 'consu'` with `is_storable` for stock tracking. The zero-cost rule checks `type == 'consu'`.
- `account.move` posted demo invoice: `amount_residual` 4,440,000.00, `payment_state` `not_paid`, due date 30 days before load day (checked in `fmcg_dev`).

- Odoo 18 Community has no Enterprise home-screen grid: the app switcher is a dropdown in the navbar.
- `res.groups.users` (`res_groups_users_rel`) already contains implied-group members in Odoo 18, so `group.users` finds approvers of a rule even when they hold a higher group.
- An `ir.attachment` with `res_id` 0 is readable only by its creator (`create_uid == env.uid`, non-system). `sudo()` keeps `env.uid`, so creating through `sudo()` keeps the requester as owner.
- `-u fmcg_sop_integrity` installs newly added dependencies (`calendar`, `project_todo`) automatically; no separate `-i` is needed.
- Report tests use `_render_qweb_html`, which needs no wkhtmltopdf. Real PDF output requires wkhtmltopdf 0.12.6. `report_action(None, data=...)` works in 18 with `docids` None.
- Html fields in demo XML must use `type="html"` with child elements, not CDATA (RelaxNG rejects).
- `calendar.event` XML needs both `start` and `stop` (stop is not computed from duration at import). Attendees via `<field model="res.partner" search=...>`.
- Dotted paths such as `commercial_partner_id.customer_rank` are not valid in `invisible`; add a related field and put it in the view.
- Fresh install logs one traceback: native `sale_project` demo order is blocked by our margin guard, Odoo logs "installed without demo data", our exception logger also logs because the register table is not yet created. Harmless.

## Edge cases resolved

- Zero-cost product → margin reads 100% → blocked as `zero_cost`.
- Batch confirm of two orders for the same customer and product now sums forecast across the batch. Before, both passed.
- Delivery to a child address → checks run on `commercial_partner_id`.
- Delivery on a picking without partner → no crash (`ensure_one` fixed).
- `payment_state = in_payment` → treated as paid.
- Missing lot / missing expiration on a tracked product → blocked (fail-safe).
- Return receipts → excluded from lead time.
- Return to vendor is an `outgoing` picking → holds apply only when `location_dest_id.usage == 'customer'` (found during planning).
- Internal or dropship transfer to a customer location → held (final review finding 8).
- Approved SO edited afterwards (lines, customer, pricelist, cost) → approval reset; pending request → Blocked.
- Approval on a closed or cancelled document → refused.
- Reject path: rejected row is closed; the next block opens a new row.
- Stock user cannot set `fmcg_credit_released` via RPC or write (final review finding 1).
- Block creator cannot approve (`create_uid` check, final review finding 9).
- Sibling rows of the same group on a document are released with the approved flag (final review finding 3).
- Logging failure no longer replaces the block message; the error is logged and the `UserError` is still raised (final review finding 6).
- Lead time seller match uses commercial partner, variant or template-wide row, and company (Task 4 review).

## Research references

Verified 2026-11-29 (publisher page + full-text PDF): Bidari et al. 2025 JTMIT doi:10.55826/jtmit.v4iI.414 (25% distributor / 11% retailer, organic veg case); Al-khazan & Mansur 2026 JTMIT doi:10.55826/jtmit.v5i4.1980 (5.175 cumulative ratio, hypothetical simulation); Ghania et al. 2026 Simetris doi:10.24176/simet.v17i1.16723 (494 of 1,081 articles, 2020-2025, F-AHP); Zahira & Setyawan 2025 JITI Untar doi:10.24912/jitiuntar.v13i3.37281 (total cost -71%, expiration cost -100%, 7 products/12 months). Added 2026-11-30 (publisher pages opened): Eppen & Martin 1988 Management Science doi:10.1287/mnsc.34.11.1380; Chopra, Reinhardt & Dada 2004 Decision Sciences doi:10.1111/j.1540-5414.2004.02332.x; Hansen, Transchel & Friedrich 2023 EJOR doi:10.1016/j.ejor.2022.11.041; Grosse-Ruyken, Wagner & Jönke 2011 IJSOM doi:10.1504/IJSOM.2011.041987 (page range not verified; Chopra, Hansen and Grosse-Ruyken DOIs also checked on Crossref). Reddit practitioner claims: not cited. See `docs/RESEARCH_FOUNDATION.md`.

## Known limitations (suite work, 2026-11-30)

- Dark mode unsupported; theme not visually checked on Settings, Calendar, To-Do, Dashboards; shared `.btn`/`.badge` rules are not shielded from the cockpit; `:has()` is used in the apps menu; one 448-line SCSS.
- Playbook kanban, cockpit PDF/CSV buttons, S&OP calendar and the executive report HTML were checked in a browser by the controller (docs/img); the real PDF (wkhtmltopdf) and the PDF/portal look of the theme stay unverified; no page-break rules.
- "panduan <other keyword>" routes elsewhere; `SOP_RE` excludes only `SOP/` or `SOP-` plus digit; articles read with `sudo()`.
- `_fmcg_schedule_missing_todos` may re-create To-Dos for requested rows whose document is closed; confirm/`_action_done` hooks are only partly tested; no inactive or portal exclusion tests.
- CSV formula guard ignores leading whitespace; old-export unlink and new create are not atomic; includes all register states in the period; `period` not validated.
- Demo calendar visits include weekend dates; demo To-Dos for existing Requested rows need `_fmcg_schedule_missing_todos`.

## Next steps

1. Confirm GitHub repo name and visibility with the user, then push `feat/fmcg-sop-integrity` (not done).
2. Browser UAT as non-admin users, cases in `docs/UAT_TEST_CASES.md` (UI-01 to UI-06 not yet run).
3. Fresh-DB check: install with demo data, and check invoice posting on a fresh DB (chart of accounts load order, untested).
4. Add `Form()`-based server tests for the partner, SO and picking forms (final review objection 3: `get_views` does not run onchange or compute).
5. Set the salesperson on demo orders (or in the demo file) so `sales.demo` can request on them.
6. Record the demo from `docs/DEMO_SCRIPT.md`; browser-check the segregation-of-duties refusal and calendar buttons.
7. Optional: final-review minors 10–19 (see README known limitations).
8. Install wkhtmltopdf 0.12.6 (needs user OK for the download and the installer), then check the cockpit PDF and a sales order PDF with the theme.
9. Re-record the demo from `docs/DEMO_SCRIPT.md` (the `docs/img/suite-*.png` screenshots are already captured).
10. Push `feat/suite-theme` (stacked on `feat/cockpit-copilot`) after the user confirms.

## 2026-11-30 — PDF verification (wkhtmltopdf installed)
- wkhtmltopdf 0.12.6 (patched qt) installed by the user from the official unsigned macOS pkg.
- S&OP Executive Report: 6/6 PDF renders OK (docs/img/suite-report-pdf.png).
- Standard Odoo documents (sale order, invoice): intermittent `Segmentation fault: 11` (exit -11) in the macOS wkhtmltopdf build — 2/6 OK via Odoo; 3/10 crashes on the bare body HTML even with no CSS/images/scripts, while a trivial page never crashes. Root cause: instability of the archived macOS build on macOS 14, not our module/theme. Mitigation: retry, or run Odoo on Linux/Docker for customer PDFs.
- Odoo fetches report CSS via `web.base.url` (here http://localhost:8069); printing from a server on another port renders unstyled PDFs. A styled SO PDF renders with Odoo's normal layout — theme does not break customer documents.

## 2026-11-30 — Live demo data, scroll fix, Dashboards/Discuss theme (branch feat/live-demo-polish)

- **Scroll bug root cause:** Odoo 18 `html .o_web_client > .o_action_manager > .o_action { overflow: hidden }` (0,3,1) beat `.o_fmcg_cockpit { overflow: auto }`. Fixed with a more specific selector. Native views were never affected (they scroll inside `.o_content`). SCSS changes reach non-debug users only after a server restart.
- **Data source decision:** user chose Kaggle. Dataset: Beata Faron, "FMCG Daily Sales Data (2022–2024)", CC0, synthetic by its author's own statement. Raw CSV is never committed; `tools/kaggle_prepare.py` writes `data/kaggle/fmcg_sku.csv` + `fmcg_monthly.csv` (2024, monthly × sku × channel × region).
- **Seeder:** `fmcg.kaggle.seed._kaggle_seed(commit=True)` from `odoo shell`, resumable per month (`fmcg_sop_integrity.kaggle_seed_month`). Replays through real flows, guards active. Lead time measured by setting `date_approve = now - delivery_days` before validating the receipt. Late payers' deliveries are attempted only after the month is committed, because the hold writes the register row on its own cursor (FK error otherwise).
- **Generated (not Kaggle):** 4 projects with tasks, 3 Discuss channels (`fmcg.kaggle.extras`).
- Backup before seeding: `pg_dump` of fmcg_dev taken in the session scratchpad.
- **Seed result on fmcg_dev (27.5 min):** 30 products, 27 customers, 5 vendors, 350 SOs (Dec 2025–Nov 2026, Rp 32,9 bn confirmed), 62 POs, 60 bills, 314 customer invoices (19 open), 385 done pickings, 4 projects / 19 tasks, 3 Discuss channels. Both late payers' November deliveries were held by the overdue rule (Rp 83,9 jt and Rp 88,7 jt).
- KPI pill capped at ">+999%" (cockpit + PDF): a near-empty previous period made "+173635%".
- Seeder tests hide the seeded records' refs inside the rolled-back test transaction so they pass on a seeded DB.
- **2026-11-30 scroll sweep (user still saw clipped pages):** swept every app as sales manager and finance (lists, kanbans, forms, calendar, Dashboards, Discuss, Accounting dashboard, Purchase, Inventory overview, graph) at 1152×648, by scrolling every scroll container to its end and listing visible content still off-screen. Only the **pivot** failed: the theme's rounded pivot card had `overflow: hidden`, clipping the right-hand columns of wide pivots (2097px table in a 1086px card) with no scrollbar. Now `overflow: auto` + regression test. Settings was not swept (needs admin).
- **Inbox (2026-11-30):** `fmcg.kaggle.extras._extras_inbox` posts 8 internal notes (`mail.mt_note`) from division contacts on real records to admin + demo users; param `kaggle_seed_inbox`. Needed `notification_type = 'inbox'` (all users were "email": Inbox empty, mails queued). Comment subtype also mailed customer/vendor followers, so notes only. User approved switching admin to inbox.
- Dashboards "empty again" report: not reproduced — all 4 dashboards show data for finance and sales manager, and warehouse quants exist; waiting for the user's screenshot.
