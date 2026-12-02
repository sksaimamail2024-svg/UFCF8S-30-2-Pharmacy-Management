# Final Implementation and Verification Report

## 1. Initial project status

The inherited implementation already contained a layered desktop foundation,
SQLite schema/migrations, repositories, Unit of Work, services, authorization,
audit logging, demonstration fixtures, functional Inventory and Supplier Order
GUIs, and 145 passing tests. The fresh baseline collected 145 tests: all passed
with 93% statement coverage.

The environment was verified as Python 3.13.5, PySide6 6.12.0, SQLite 3.49.1,
pytest 9.2.0, pytest-qt 4.5.0 and pytest-cov 7.1.0.

## 2. Confirmed defects identified

1. Archived-medicine adjustment: a zero-quantity batch belonging to an archived
   medicine could receive a later positive adjustment through the service.
2. Historical order identity (corrected in the preceding increment): archived
   medicines could display only an internal ID in terminal order detail.
3. Windows dialog contrast/sizing: native dark dialog backgrounds conflicted
   with navy labels, and compact controls clipped purpose/date/action text.
4. The order-entry dialog omitted the draft total shown in the approved
   wireframe and cramped its Remove action.

No further stock/order correctness defect was confirmed after reviewing domain
validation, repositories, service authorization, parameterized queries,
transactions, status/receipt rules, audit writes and boundary tests.

## 3. Defects corrected

`InventoryService.adjust_stock()` now loads the batch's parent medicine inside
the same Unit of Work and rejects every adjustment when it is archived, before
any quantity, movement or audit write. A regression test verifies unchanged
quantity and counts.

Dialogs now use the light project palette, wider inventory forms, readable
checkboxes and full receipt dates. Order-entry rows are tall enough for native
controls, the Remove button is readable, and a live total is calculated from
quantity multiplied by integer pence.

## 4. Files modified or created

Core/test changes:

- `ccp/services/inventory.py`
- `ccp/ui/main_window.py`
- `ccp/ui/inventory.py`
- `ccp/ui/orders.py`
- `tests/integration/test_inventory_service.py`
- `tests/integration/test_end_to_end_workflow.py`
- `tests/gui/test_order_page.py`

Documentation/evidence:

- `README.md`
- `docs/TEAM_INTEGRATION_GUIDE.md`
- `docs/ASSESSMENT_COMPLIANCE_REVIEW.md`
- `docs/VIVA_REVISION_GUIDE.md`
- `docs/FINAL_COMPLETION_REPORT.md`
- `evidence/README.md`
- `evidence/automated/`, `evidence/manual/`, `evidence/screenshots/` and
  `evidence/coverage/`

## 5. Functional improvements

- Archived catalogue records cannot regain stock through direct service calls.
- The exact nine-scenario stock/order workflow is reproducible as one isolated
  integration test.
- Order-entry users see the calculated draft total before saving.
- Dialogs and receipt fields are readable under the real Windows Qt platform.
- Team integration and production-authentication boundaries are explicit.

## 6. Final automated test results

Final command collected 147 tests. Results: 147 passed, 0 failed, 0 errors,
0 skipped. The run completed in 8.57 seconds (JUnit suite time 8.334 seconds).
No pytest warning summary was emitted. Python compilation of `ccp` and `tests`
also completed successfully.

## 7. Measured coverage results

Overall statement coverage: 93% (2,130 statements; 150 missed).

Important modules:

| Module | Coverage |
|---|---:|
| Bootstrap | 100% |
| OrderService | 97% |
| InventoryService | 96% |
| Authorization | 96% |
| Demo data | 96% |
| Supplier Orders UI | 95% |
| MainWindow | 94% |
| Database migrations | 93% |
| Inventory UI | 92% |
| Order repository | 90% |
| Inventory repository | 89% |
| Audit writer | 89% |
| Domain models | 88% |

Remaining uncovered statements are mainly defensive branches (connection or
migration failures), dialog cancellation/error branches, invalid protocol DTO
construction and application event-loop lines. Coverage is not treated as a
substitute for requirement verification.

## 8. Manual GUI verification results

The application was rendered with `QT_QPA_PLATFORM=windows` at 1180 x 760.
Dashboard, Inventory, Supplier Orders, add/edit/batch/adjustment/order/receipt
dialogs, Finance read-only permissions, low-stock state, invalid overdraw,
PLACED/PROCESSING/DISPATCHED/RECEIVED states and final quantity 105 were
visually inspected. Seventeen current screenshots are retained. The inspected
captures show no remaining clipping, overlap or contrast defect in scope.

## 9. Security verification results

- Protected service calls enforce the role-permission matrix.
- Finance order writes and other unauthorized operations are disabled in the
  GUI and rejected by services.
- SQL values are bound parameters.
- Foreign keys are enabled per connection.
- Audit writes share the business transaction.
- Demo sessions are clearly identified as temporary, not authentication.

Production active-account verification and session trust remain the Account
module's responsibility.

## 10. Database consistency results

Tests verify foreign keys, constraints, migration idempotence and rollback on
repository/audit failures. Invalid adjustments leave quantities, movements and
audit unchanged. Receipt conflicts roll back every line. A received order can
replenish stock only once. The exact acceptance database was reopened and
retained medicine data, two batches, 105 usable units and RECEIVED status.

## 11. Assessment requirements satisfied

This contribution provides a native desktop application, object-oriented
layers, database integration, medicine/stock management, low/out/expiry alerts,
digital supplier orders and tracking, role authorization, audit logging,
invalid-input handling, demonstration data, manual visual evidence and unit,
integration, GUI, CLI and end-to-end automated tests.

## 12. Remaining requirements and limitations

Accounts/login, User Request Handling, Prescription/Patient Verification,
Billing, Reporting and Complaints remain group-owned. The page-6 pharmacy name,
postcode, medicine quantity and comments workflow belongs to User Request
Handling and needs its own agreed model; it is not silently mapped to supplier
orders. No dispensing service, payment processing, report export, partial
delivery or multi-PC database deployment is implemented.

## 13. Team integration readiness

The shared composition root, module registry, role/permission foundation,
migrations and service/repository conventions are ready for teammates. The
integration guide documents how to add pages, services, repositories,
permissions, tables and tests without bypassing transaction or stock rules.

## 14. Run the final application

```powershell
cd "D:\saima group project\Project"
.\.venv\Scripts\Activate.ps1
$env:QT_QPA_PLATFORM = "windows"
python app.py --demo
```

## 15. Run the final test suite

```powershell
cd "D:\saima group project\Project"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -v --cov=ccp `
  --cov-report=term-missing `
  --cov-report=html:evidence/coverage/html `
  --junitxml=evidence/automated/pytest-results.xml
```

No Git or GitHub operation was performed.

