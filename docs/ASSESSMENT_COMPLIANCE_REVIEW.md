# Assessment Compliance Review

## Scope and evidence basis

This review compares the implemented shared foundation, Inventory Management
and Supplier Order Management modules with the supplied assessment brief and
approved design baseline. It does not assess unfinished teammate modules as if
they were complete.

## Requirements satisfied in this contribution

| Requirement | Implemented evidence |
|---|---|
| Desktop object-oriented application | PySide6 `MainWindow`, pages and dialogs; validated domain classes and services |
| Database integration | Versioned SQLite schema, foreign keys, constraints, repositories and persistence tests |
| Medicine records | Add, read, update and safe soft archive |
| Stock quantities | Batch-level quantities and immutable movement history |
| Low/out-of-stock | Per-medicine reorder threshold with boundary tests |
| Near expiry | Inclusive 30-day warning and expired-stock exclusion |
| Supplier orders | Active references, multi-line orders and integer-pence totals |
| Order tracking | PLACED -> PROCESSING -> DISPATCHED -> RECEIVED, with permitted cancellation |
| Security | Role/permission checks in services plus permission-aware GUI controls |
| Audit | Critical stock/order writes log actor, action, time and target in the same transaction |
| Invalid data | Domain validation, database constraints, controlled GUI feedback and rollback tests |
| Automated testing | Unit, integration, GUI, CLI, migration and end-to-end tests |
| Manual/visual testing | Real Windows Qt rendering inspected and screenshots captured locally |

## Confirmed implementation defects corrected

1. `InventoryService.adjust_stock()` previously checked the batch but not its
   parent medicine. A zero-quantity batch could remain after medicine archival
   and later receive a positive adjustment. The service now requires the parent
   medicine to be active before any adjustment. Regression proof verifies no
   quantity, movement or audit side effects on rejection.
2. Supplier-order history originally resolved line names from the active-only
   stock query. A legitimately archived medicine then appeared as an internal
   numeric fallback. Missing identities are now resolved through the
   inactive-inclusive medicine read, with lifecycle regression proof.

## Design and implementation discrepancies

- The design proposal names Python 3.12; the verified implementation environment
  is Python 3.13.5.
- The class diagram abbreviates repository/service signatures. The implementation
  additionally exposes `get_medicine`, `list_batches`, active supplier lookup,
  richer query DTO fields, and explicit repository methods such as
  `save_status`. These are refinements, not architectural changes.
- The design wireframe mentions opening Inventory from a specific overview
  alert/filter. The current overview displays priority alerts and refreshes, but
  does not provide per-row deep-link actions. This is an optional usability
  enhancement, not a missing stock calculation.
- The design correctly labels production authentication as future Account-module
  work. Current demo sessions must not be described as genuine authentication.

## Page 6 request test case

The example asks a Stock Manager to record a request using pharmacy name,
postcode, medicine name, quantity and comments. This data describes a new
medicine request, not the implemented external supplier order aggregate, which
requires a known active supplier and active catalogue medicines.

The workflow belongs to User Request Handling. It needs an agreed request
entity/table, requester/pharmacy fields, lifecycle, permissions and handoff to
Stock Management. Implementing it inside `SupplierOrder` would mix two business
concepts and conflict with the approved schema. It is therefore a documented
team integration dependency, not silently treated as completed functionality.

## Security and integrity findings

- SQLite statements use bound parameters; the only formatted SQL fragments are
  internally constructed placeholders/static clauses.
- Service methods enforce permissions even if invoked without the GUI.
- Foreign keys are enabled on every connection and destructive references are
  restricted.
- Check/unique constraints protect core persisted invariants.
- Business writes and audit events share one immediate transaction and roll back
  together.
- Receipt status prevents duplicate stock replenishment.
- `UserContext` is trusted input. Production identity, active-account checking
  and session invalidation remain an Account-module dependency.
- Audit details intentionally exclude passwords and patient-sensitive content.

## Remaining requirements and ownership

Accounts/login, request handling, prescription/patient verification, billing,
reports and complaints remain group-owned. The whole group must ensure its final
UML and test evidence cover those modules. Contribution/methodology evidence is
a student/group responsibility and must remain genuine; this project does not
fabricate Git evidence.

