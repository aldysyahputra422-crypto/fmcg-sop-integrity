# UAT test cases: fmcg_sop_integrity

Manual acceptance cases for the demo database (`fmcg_dev`, demo loaded once). Expected messages are copied from the module code. Run them in the order given, because the cases share the demo orders and register rows.

## Preconditions

1. The demo data is loaded once (see the README, "Loading the demo data").
2. The demo orders S00790 and S00791 are owned by the system user, so `sales.demo` cannot see them. As admin, open each order and set **Salesperson** to Sari (Sales). Otherwise UAT-01, UAT-02, UAT-06 and UAT-07 fail for the sales user for a reason unrelated to the controls.
3. Demo logins: `sales.demo`, `salesmgr.demo`, `finance.demo` (password `demo`, local demo only).
4. Menu: **FMCG S&OP Control > Exception Register**. Its default filter is **Open**.
5. Order names (S00790, S00791) and picking names (WH/OUT/00546, WH/OUT/00547) are from the verified database. Use the names shown on your own database if they differ.
6. Dates are relative to the load day. The "days" numbers in the expected results below are the values on the load day (10 and 30) and grow or shrink with the calendar.

## Cases

| ID | Role / login | Steps | Expected result |
|---|---|---|---|
| UAT-01 | Sales, `sales.demo` | Open S00790 (low-margin quotation). Click **Confirm**. | Error: `S00790: margin 5.17% < 8.00%`. Order stays Quotation. One register row: rule Margin, state Blocked, measured 0.0517, threshold 0.08, attempt count 1. |
| UAT-02 | Sales, `sales.demo` | Open S00791 (over-forecast quotation: UHT 800 units). Click **Confirm**. | Error: `S00791: UHT Milk 200 ml 800.0 exceeds 150% of monthly forecast cap (750.0)`. Order stays Quotation. One register row: rule Forecast Cap, state Blocked, measured 800.0, threshold 750.0. |
| UAT-03 | Warehouse, `sales.demo` (stock user) | Open WH/OUT/00546 (yogurt lot YOG-NEAR to Modern Trade). Click **Validate**. | Error: `WH/OUT/00546: lot YOG-NEAR of Chilled Yogurt 150 g has 10 days shelf life left, customer requires 30`. Picking not done. Register row: rule Shelf Life, state Blocked. The row form shows **no** Request Override button. |
| UAT-04 | Warehouse, `sales.demo` | Open WH/OUT/00547 (UHT to UD Grosir Arjuna Malang). Click **Validate**. | Error: `WH/OUT/00547: customer UD Grosir Arjuna Malang has overdue invoices (oldest 30 days past due, limit 14)`. Picking not done. Register row: rule Overdue Invoices, state Blocked. |
| UAT-05 | Purchase or admin (any user who can read vendor prices) | Open **FMCG S&OP Control > Vendor Lead Time**. | Three rows: KUD Susu Sejahtera Pasuruan / UHT Milk 200 ml, KUD Susu Sejahtera Pasuruan / Chilled Yogurt 150 g, PT Kemasan Prima Sidoarjo / Ice Cream Cup 100 ml. Each shows delay 7, actual lead time 6.50, receipts measured 4, variance 2.25. |
| UAT-06 | Sales `sales.demo` requests; Sales Manager `salesmgr.demo` approves | After UAT-01: `sales.demo` opens the Margin row in the register and clicks **Request Override**. Then `salesmgr.demo` opens the same row and clicks **Approve**. Then `sales.demo` confirms S00790 again. | After request: state Approval Requested; chatter `Override requested by Sari (Sales).`. After approval: state Approved; approved by Budi (Sales Manager); chatter `Override approved by Budi (Sales Manager).`; S00790 shows "S&OP Manager Approved" ticked. Confirm again: order confirmed (Sales Order). |
| UAT-07 | Sales `sales.demo` requests; Sales Manager `salesmgr.demo` rejects | After UAT-02: `sales.demo` opens the Forecast row and clicks **Request Override**. `salesmgr.demo` opens the row and clicks **Reject**. Then `sales.demo` confirms S00791 again. | After reject: state Rejected; chatter `Override rejected by Budi (Sales Manager).`; S00791 still a quotation, not flagged. Confirm again: blocked again, and a **new** register row (state Blocked, attempt 1) appears. The rejected row stays Rejected. |
| UAT-08 | Sales Manager `salesmgr.demo` (self-approval) | After UAT-07: `salesmgr.demo` opens the new Blocked Forecast row for S00791, clicks **Request Override**, then **Approve**. | Error: `Requester cannot approve their own exception`. Row stays Approval Requested. S00791 is not flagged. |
| UAT-09 | Sales Manager `salesmgr.demo` blocked; admin requests; `salesmgr.demo` approves | `salesmgr.demo` confirms a new quotation with a yogurt line at 5800 for 100 units to PT Minimarket Nusantara Surabaya (blocked by margin). Admin opens that row and clicks **Request Override**. `salesmgr.demo` opens the row and clicks **Approve**. | Error: `The user whose action was blocked cannot approve this exception`. Row stays Approval Requested. The register check is that the user who triggered the block cannot approve, even with the Sales Manager group. |
| UAT-10 | Accounting `finance.demo` releases a credit/overdue hold; Sales Manager `salesmgr.demo` tried first | After UAT-04: `sales.demo` opens the Overdue row for WH/OUT/00547 and clicks **Request Override**. Then `salesmgr.demo` opens the row and clicks **Approve** (negative check). Then `finance.demo` opens the row and clicks **Approve**. Then `sales.demo` clicks **Validate** on WH/OUT/00547. | Sales Manager approval: error `You are not allowed to decide this exception.` Finance approval: row Approved; the picking shows "Credit Released" ticked. Validate: picking done. |
| UAT-11 | Warehouse `sales.demo` (shelf-life request refused) | After UAT-03: open the Shelf Life row for WH/OUT/00546. | No **Request Override**, **Approve** or **Reject** button is shown. The shelf-life hold cannot be requested or decided. If the request is forced through RPC, the error is `The shelf_life rule cannot be overridden.` and the row stays Blocked. The picking can only be cleared by fixing the lot or the stock. |

## UI checks (not yet verified in a browser)

These checks have **not** been run in a browser. Tests only confirm that each view loads and each action domain evaluates (`tests/test_views.py`). Run them as a non-admin user before presenting.

| ID | Check | Status |
|---|---|---|
| UI-01 | Each **FMCG S&OP Control** submenu opens without a client error: Exception Register, Margin Watch, Credit & Overdue Holds, Shelf-Life Watch, Vendor Lead Time. | Not checked in a browser |
| UI-02 | Exception Register **pivot** renders with rule as rows and creation month as columns. | Not checked in a browser |
| UI-03 | Exception Register **graph** renders as a bar chart counting rows by rule. | Not checked in a browser |
| UI-04 | Exception form buttons match the state: Request Override only while Blocked and not shelf life; Approve and Reject only while Approval Requested and only for the right group. | Not checked in a browser |
| UI-05 | Exception form **Decision** box shows an empty decision note (read-only), and the chatter accepts a message from a read-only approver. | Not checked in a browser |
| UI-06 | Vendor Lead Time, Margin Watch, Credit & Overdue Holds and Shelf-Life Watch list rows match the cases above without client error. | Not checked in a browser |
