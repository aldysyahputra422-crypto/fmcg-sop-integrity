# FMCG S&OP Integrity Controls for Odoo 18

`fmcg_sop_integrity` is an Odoo 18 Community addon that turns Sales & Operations Planning policy into controls at the moment a transaction happens. A sales order that breaks margin or forecast policy cannot be confirmed. A delivery that breaks customer credit or shelf-life terms cannot be validated. Every block is written to an Exception Register, where it is requested, approved or rejected by the right role, with segregation of duties and a full audit trail. It reuses native Odoo flows (sales, stock, purchasing, accounting, product expiry) instead of building parallel screens, and it ships with 68 automated tests and East Java demo data.

## Problem and control

| Supply-chain problem | Control | Where it fires |
|---|---|---|
| Over-ordering and bullwhip: customers order far above their forecast | Monthly forecast cap per customer and product | Sales order confirm |
| Margin leakage and zero-cost lines that hide a costing gap | Minimum margin guard and zero-cost block | Sales order confirm |
| Bad debt: deliveries to customers with overdue invoices or over their credit limit | Overdue and credit holds on the delivery | Delivery validate |
| Modern Trade shelf-life rejections at the store door | Shelf-life hold against each customer's minimum remaining life | Delivery validate |
| Static vendor lead times that drift from reality | Self-correcting lead time (running mean and variance from actual receipts) | Receipt done |
| Exceptions handled off-system, with no owner and no audit trail | Exception Register with request, approval, segregation of duties | All of the above |

## Architecture

```mermaid
flowchart LR
    SO["Sales order confirm"] --> SG["Sale guard: margin, zero cost, forecast cap"]
    DV["Delivery validate to a customer"] --> DG["Delivery holds: overdue, credit, shelf life"]
    RC["Receipt done"] --> LT["Lead time: Welford mean and variance on supplierinfo"]
    SG -- breach --> REG["Exception Register (separate cursor, survives rollback)"]
    DG -- breach --> REG
    REG --> REQ["Override requested by the document owner"]
    REQ --> SM["Sales Manager approves: margin, zero cost, forecast"]
    REQ --> AM["Accounting Manager approves: overdue, credit"]
    DG -. "shelf life: no override" .-> HARD["Hard block"]
    SM --> FS["Approved flag on the sale order"]
    AM --> FP["Credit released flag on the delivery"]
    FS -- bypasses --> SG
    FP -- bypasses --> DG
    SG -- breach --> UE["UserError: the action is rolled back"]
    DG -- breach --> UE
```

The rule checks run before the native action, so the outer transaction holds no locks that the logging cursor could wait on. Register rows are written on a fresh cursor and committed, so they survive the rollback that the `UserError` causes.

## Rules and thresholds

| Rule | Triggered on | Block when | Who can override |
|---|---|---|---|
| Margin | Sales order confirm | Margin below 8% (native `sale_margin`, tax excluded) | Sales Manager |
| Zero cost | Sales order confirm | A goods line has zero purchase cost | Sales Manager |
| Forecast cap | Sales order confirm | Customer's confirmed quantity for the product in the calendar month, plus this order and any other order in the same batch, exceeds 150% of the product's monthly cap. Cap 0 means no cap | Sales Manager |
| Overdue invoices | Delivery validate to a customer | Posted, unpaid invoices are past due by more than the customer's limit (default 14 days) | Accounting Manager |
| Credit limit | Delivery validate to a customer | Receivable exceeds the credit limit, when the customer's credit limit is enabled | Accounting Manager |
| Shelf life | Delivery validate to a customer | A lot has less than the customer's minimum remaining life (default 30 days), or the lot or expiry date is missing | Nobody. Hard block |

Notes:
- Holds apply to any transfer whose destination is a customer location. Vendor returns are never held. Dropship and internal transfers to a customer are held by design.
- Customer checks use the commercial partner, so child addresses share one credit and overdue position.
- Forecast checks are per customer (commercial partner), per product and per calendar month, in the user's timezone (Asia/Jakarta in the demo).
- An approved sale order is released on the rules of that approver's group only. Editing the order lines or the customer after approval resets the flag, and a pending request goes back to Blocked.

## Approval and segregation of duties

1. A block creates one register row per failed rule, product and document. Repeated attempts on the same open row increase its attempt counter instead of adding rows.
2. The document owner (anyone with write access to the document) clicks **Request Override**.
3. An approver in the rule's group clicks **Approve** or **Reject**.
4. The approver must not be the requester, and must not be the user whose action was blocked.
5. Approval sets the flag on the document (sale order or delivery). Every open rule of the same group on that document is released together, and each row keeps its own decision in the chatter.
6. The flag can only be set through the approval path. Managers cannot tick it directly.

Shelf-life rows cannot be requested, approved or rejected.

## Demo walkthrough

The demo uses fictional East Java companies and products:

- **Products:** UHT Milk 200 ml, Chilled Yogurt 150 g, Ice Cream Cup 100 ml. All are lot-tracked with expiry dates and use FEFO removal.
- **Vendors:** KUD Susu Sejahtera Pasuruan (milk and yogurt) and PT Kemasan Prima Sidoarjo (ice cream cups). Each has four receipts measured.
- **Customers:** PT Minimarket Nusantara Surabaya (Modern Trade, 30-day shelf-life minimum, credit limit set) and UD Grosir Arjuna Malang (General Trade, 7-day minimum, with a posted invoice of about 4.44M that is 30 days overdue).

| Scenario | Object | Expected result |
|---|---|---|
| Low-margin order | Sales order S00790 (yogurt at 5.17% margin) | Confirm blocked: margin rule |
| Over-forecast order | Sales order S00791 (UHT, 800 units against a 750 limit) | Confirm blocked: forecast cap rule |
| Near-expiry delivery | WH/OUT/00546 (yogurt lot YOG-NEAR, 10 days left, Modern Trade needs 30) | Validate blocked: shelf-life hold, no override |
| Overdue delivery | WH/OUT/00547 (UHT, UD Grosir Arjuna) | Validate blocked: overdue hold |
| Vendor lead time | Vendor Lead Time menu | Three supplier rows: delay 7 days, measured mean 6.50, 4 receipts, variance 2.25 |

Demo users (local demo only, password `demo`):

| Login | Name | Role |
|---|---|---|
| `sales.demo` | Sari (Sales) | Salesperson, also stock user |
| `salesmgr.demo` | Budi (Sales Manager) | Sales Manager |
| `finance.demo` | Rina (Finance Manager) | Accounting Manager |

**Precondition.** The two demo orders are owned by the system user, so the native salesman rule hides them from `sales.demo`. As admin, open S00790 and S00791 and set the Salesperson to Sari (Sales) first, or run the sales steps as admin.

**Try it:**
1. Log in as `sales.demo`. Open S00790 and confirm. The block message appears, and a register row is created.
2. Open **FMCG S&OP Control > Exception Register** (the Open filter is on). Open the row and click **Request Override**.
3. Log in as `salesmgr.demo`. Open the same row and click **Approve**. The row is approved, and S00790 is flagged as approved.
4. As `sales.demo`, confirm S00790 again. It now confirms.
5. As `sales.demo`, open WH/OUT/00546 and click Validate. It is blocked by the shelf-life hold, and the row has no Request Override button.
6. As `sales.demo`, open WH/OUT/00547 and click Validate. It is blocked by the overdue hold. Request an override from the register, then log in as `finance.demo` and approve. The delivery now shows Credit Released, and Validate succeeds.
7. Open **Margin Watch**, **Credit & Overdue Holds**, **Shelf-Life Watch** and **Vendor Lead Time** to see each watch list.

Full step-by-step cases are in [docs/UAT_TEST_CASES.md](docs/UAT_TEST_CASES.md).

## Install and test

Odoo 18 Community source lives in `odoo/` and the Python environment in `venv/`. Both are gitignored, as is `odoo.conf`, which holds the local admin password.

Install into a new database:

```sh
venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -i fmcg_sop_integrity --stop-after-init
```

Run the test suite (68 tests):

```sh
venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -u fmcg_sop_integrity --test-tags /fmcg_sop_integrity --http-port 8070 --stop-after-init
```

Expected summary: `0 failed, 0 error(s) of 68 tests`.

**Loading the demo data.**
- A database created with demo data loads the demo file through the manifest's `demo` key on install. This path is not tested on a fresh install (see limitations).
- A database created without demo data (the local `fmcg_dev` used for development) needs a one-time load. Run this once:

```sh
cd /Users/mac/projects/fmcg-erp && cat <<'PY' | venv/bin/python odoo/odoo-bin shell -c odoo.conf -d fmcg_dev --no-http
from odoo.tools.convert import convert_file
convert_file(env, 'fmcg_sop_integrity', 'data/demo_fmcg.xml', {}, mode='init', noupdate=True, kind='demo')
env.cr.commit()
PY
```

  The load is **not idempotent**. A second run fails on the stock quants. Do not re-run it on the same database.
- Demo dates are relative to the load day. Lots expire 120 and 10 days after the load, and the overdue invoice is 30 days past due. The scenarios stay valid for about 90 days. Reload on a fresh database before presenting.
- `force_demo` does not work on this database because a native module's demo data fails (see engineering notes). Do not use it.

## Engineering notes

- **Native first.** The module reuses `sale_margin` (margin percent), the native credit limit and receivable, and `product_expiry` (lot expiry and FEFO removal). It adds no parallel margin or expiry fields.
- **Separate-cursor logging.** Register rows are written on `registry.cursor()` and committed before the `UserError` is raised, following the `ir.logging` pattern. In tests the cursor is switched to test mode with `registry.enter_test_mode`, so rows are visible in the same transaction.
- **Sudo, read-only where it matters.** Warehouse users cannot read invoices or receivables, so the holds read them with `sudo()`. Register writes also run under `sudo()`, but only after explicit permission checks on the requester, the approver and the document.
- **Timezone.** Month boundaries and "today" use the user's timezone (Asia/Jakarta in the demo), converted to UTC for stored datetimes.
- **Lead time.** Each receipt is one sample. The mean and variance are updated with Welford's method, and the vendor's native `delay` is set to the mean rounded half up. Receipts of a vendor return are excluded.
- **Tests.** 68 `TransactionCase` tests across six files cover every rule, the register, the approval rules and the views. Blocked actions are asserted with a helper that keeps the register row visible.

## Known limitations

- **Caps are per product, not per customer.** Per-customer forecast caps are not supported. The cap sits on the product and applies to every customer.
- **Multi-company and multi-currency are not tuned.** The register has no multi-company record rule. Credit reads use the current company. Overdue totals sum `amount_residual` without currency conversion.
- **Overdue list performance.** The overdue amount is computed per row, and the overdue search loads all matching invoices. This is fine at demo scale only.
- **Fresh-install paths are untested.** A fresh install with demo data, and posting the demo invoice on a fresh database (which depends on the chart of accounts loading first), have not been run.
- **Demo orders have no salesperson.** They are owned by the system user, so `sales.demo` cannot see or request them until a salesperson is set (see the precondition above). This is not fixed in the demo file.
- **Demo load is one-time.** The demo load is not idempotent, and its dates are relative to the load day.
- **UI not yet checked in a browser.** Menus, the pivot and graph views, and the form buttons have not been clicked through in a browser. Tests only check that the views load and their domains evaluate. A form onchange that fails would not be caught.
- **Dropship and internal transfers to customers are held by design.** This is intentional, but it can surprise operations teams.
- **Shelf life cannot be overridden.** This is intentional. Operations must fix the stock or the order.
- **Blocker record keeps only the first user.** The segregation check uses the user who first triggered the block. Later users who hit the same open row are not recorded, so they could still approve it.
- **Register rows for sale rules store the raw partner.** Delivery rules store the commercial partner, so grouping by customer can split one customer across branches.
- **Timezone source differs.** The sale-month rule uses the user's timezone, while the delivery rules use the context timezone. They can disagree in a cron or with a context override.
- **Menu visibility.** The root menu is restricted by group, but the child menus are not. A user who can see the root can open Shelf-Life Watch and get an access error if they lack stock rights.
- **Decision note is always empty.** It has no write path, because the rationale is recorded in the chatter.
- **Some messages are rough.** The "cannot be overridden" message shows the raw rule key (`shelf_life`). The block messages say nothing about the next step. A missing-lot scan logs a non-approvable shelf-life row.
- **Stale help text.** The help text on `is_sop_manager_approved` says it is "Set by a sales manager". It is now set only through the approval path.
- **Same-transaction records.** If server code creates a partner or product and confirms in one uncommitted transaction, the register row cannot be written, because the logging cursor cannot see the uncommitted parent. The block message still reaches the user, and the error is logged.
- **Test tags are mixed.** Two test files are `post_install` and the rest are `at_install`. The tag filter still works.

## References

The brief cited JTMIT (2025/2026), Jurnal Simetris (494-paper review, 2026) and Jurnal Ilmiah Teknik Industri Untar (bullwhip, cost and waste figures). None has been verified with a DOI or URL, so none is cited here as evidence.

Verified references (DOI/URL): to be added.
