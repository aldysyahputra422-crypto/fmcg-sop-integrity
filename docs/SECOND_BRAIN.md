# SECOND BRAIN — fmcg_sop_integrity

Living log for any agent/model picking this up. Newest first inside each section.

## Milestone status

| Milestone | Status |
|---|---|
| Phase 1 — Design | Approved 2026-11-29 |
| Plan (`docs/plans/IMPLEMENTATION_PLAN.md`) | Written 2026-11-29, 8 tasks, awaiting execution choice |
| Core models | Not started |
| Views + demo data | Not started |
| Tests + audit + README/UAT | Not started |

## Environment facts

- Workspace `/Users/mac/projects/fmcg-erp`; Odoo 18 source in `odoo/` (gitignored), venv in `venv/` (gitignored), `odoo.conf` gitignored (holds `admin_passwd`).
- DB `fmcg_dev`, port 8069. Only ~3 GB free SSD: keep one DB.
- Test: `venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -u fmcg_sop_integrity --test-tags /fmcg_sop_integrity --stop-after-init`
- Git: local commits only, no remote yet (gh is logged in; repo name/visibility needs user OK).
- `fmcg_dev` was created WITHOUT demo data and is empty; demo loads via `odoo.modules.loading.force_demo(env)` in `odoo-bin shell` (Task 7). `sale_margin` not yet installed (comes as dependency).
- psql: `/Applications/Postgres.app/Contents/Versions/latest/bin/psql`.

## Architecture decisions

- 2026-11-29 — **A + B**: inherit native models + `fmcg.sop.exception` register. Register row written on a separate cursor before `UserError` (Odoo `ir.logging` pattern). Spec: `docs/superpowers/specs/2026-11-29-fmcg-sop-integrity-design.md`.
- 2026-11-29 — Forecast cap is checked **per customer (commercial partner) per calendar month**, cap on `product.template`.
- 2026-11-29 — Reuse native `sale_margin.margin_percent` (fraction) and `res.partner.credit_limit`; add `product_expiry` + `sale_margin` to depends.
- 2026-11-29 — Lead time hooks `_action_done` (covers backorder wizard), Welford variance, `delay = round(mean)`.
- 2026-11-29 — Shelf-life block is hard (no override); margin/forecast approvable by Sales Manager, credit/overdue by Accounting Manager; approver ≠ requester.

## Verified Odoo 18 facts (from local source)

- `TransactionCase.assertRaises` wraps a savepoint and rolls it back → register rows written via the separate (Test)cursor vanish; tests use `_assert_blocked()` try/except helper.
- `odoo.modules.loading.force_demo(env)` exists for loading demo into a non-demo DB.

- `sale.order(.line).margin_percent`: stored, fraction, line margin uses UoM-converted `purchase_price`.
- `res.partner.credit` / `credit_limit`: groups `account.group_account_invoice,account.group_account_readonly` → warehouse users need `sudo()` to read.
- `stock.lot.expiration_date`: Datetime (product_expiry). `purchase.order.date_approve`: Datetime. `product.supplierinfo.delay`: Integer.

## Edge cases resolved

- Zero-cost product → margin reads 100% → blocked as `zero_cost`.
- Delivery to child address → checks run on `commercial_partner_id`.
- `payment_state = in_payment` → treated as paid.
- Missing lot / missing expiration on tracked product → blocked.
- Return receipts → excluded from lead time.
- Return to vendor is an `outgoing` picking → holds apply only when `location_dest_id.usage == 'customer'` (found during planning).
- Approved SO edited afterwards → approval reset.

## Research references

Pending: only verified citations (DOI/URL) go here. Unverified claims from the brief: bullwhip 25% / 5.175x (JTMIT), 494-paper review (Jurnal Simetris), 71% cost / 100% waste (J. Ilmiah Teknik Industri Untar).
