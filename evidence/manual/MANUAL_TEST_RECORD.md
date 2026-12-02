# Manual and Visual Test Record

This file distinguishes checks actually performed from screenshots still needed
for the final portfolio. Dates use the local project session date, 1 December
2026.

## Actually performed visual checks

| Test Case Number | Description | Test Dataset/Input | Expected Output | Actual Output |
|---|---|---|---|---|
| MV-01 | Render desktop overview with real Windows Qt platform | Fictional demo database; Stock Manager context | Readable navy/teal dashboard and truthful disabled modules | Passed: header, navigation, metrics and priority-alert table rendered without clipping |
| MV-02 | Render Inventory page | Fictional demo medicines/batches | Search/filter row, stock table, batch area and permission-aware actions visible | Passed: tables and controls were readable at 1180 x 760 |
| MV-03 | Render Supplier Orders page and select dispatched order | Three fictional demo orders | Order list, totals, details and receipt action displayed | Passed: selected line and state-specific action rendered correctly |

These are visual rendering checks, not claims that a person manually typed every
business workflow. Automated GUI and integration tests provide the functional
proof for those workflows.

## Exact acceptance workflow execution

The nine scenarios in the finalisation request were genuinely executed as an
isolated automated integration workflow in
`tests/integration/test_end_to_end_workflow.py`. It creates the specified
Paracetamol Test data, verifies 50 -> 5 -> rejected overdraw -> 105 units,
verifies the £150.00 order lifecycle, rejects a duplicate receipt, checks
movement/audit records and reopens the same database.

| Test Case Number | Description | Test Dataset/Input | Expected Output | Actual Output |
|---|---|---|---|---|
| AT-01 | Create medicine | Paracetamol Test; 500 mg; Pain relief; reorder 10; unrestricted | Created as OUT | Passed: created and query returned OUT |
| AT-02 | Create stock batch | PARA-TEST-001; quantity 50; future expiry; Initial testing stock | Usable quantity 50 | Passed: usable quantity was 50 |
| AT-03 | Trigger low stock | Adjust first batch by -45 | Quantity 5 and LOW | Passed: quantity was 5 and status LOW |
| AT-04 | Reject overdraw | Adjust remaining 5 by -10 | Rejected; quantity stays 5 | Passed: `ValidationError`; persisted quantity remained 5 |
| AT-05 | Create supplier order | Active demo supplier; quantity 100; £1.50 | PLACED; total £150; stock still 5 | Passed: status PLACED, total 15,000 pence, stock 5 |
| AT-06 | Progress order | PROCESSING then DISPATCHED | Correct statuses; stock still 5 | Passed: both transitions persisted and stock remained 5 |
| AT-07 | Receive delivery | PARA-TEST-002; quantity 100; future expiry | RECEIVED; stock 105; IN STOCK; one movement/audit | Passed: all expected values and records verified |
| AT-08 | Duplicate receipt | Submit same receipt after RECEIVED | Rejected; stock stays 105 | Passed: rejected because order was not DISPATCHED; stock remained 105 |
| AT-09 | Persistence | Re-bootstrap same isolated database | Medicine, two batches, RECEIVED order and 105 units remain | Passed: all records and calculated stock survived reopen |

These AT cases are automated integration evidence, despite being listed here
for the assessment's table format. MV cases above are the manually inspected
visual evidence.

## Portfolio screenshot checklist

Use the generated screenshots in `evidence/screenshots/` where applicable. The
student should additionally capture any live interaction screenshot required by
the final portfolio and verify that it matches the current build.

- Dashboard and priority alerts.
- Inventory list showing low, out-of-stock and near-expiry examples.
- Add/edit medicine dialog.
- Add batch and stock adjustment dialogs.
- Invalid stock adjustment rejection.
- Supplier order list and selected detail.
- Record order and receipt dialogs.
- Finance/read-only authorization state.
- Final automated test terminal output.
- HTML coverage summary.

Do not label a screenshot as evidence for an interaction it does not visibly
show.

