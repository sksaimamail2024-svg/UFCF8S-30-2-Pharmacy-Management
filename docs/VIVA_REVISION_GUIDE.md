# Individual Viva Revision Guide

Use this guide to locate and explain the actual implementation. Practise the
modification exercises without relying on generated code.

## Architecture and startup

`app.py:main()` parses `--demo`, `--database` and `--initialize-only`.
`bootstrap_application()` in `ccp/bootstrap.py` applies migrations, loads safe
demo fixtures when requested, constructs factories/services and returns an
`ApplicationContainer`. `run_desktop()` creates the Qt application and
`MainWindow`.

Explain why this is dependency injection: services receive Unit of Work,
repository and audit factories; they do not construct SQLite connections.

## Object-oriented design and SOLID

- Encapsulation/invariants: frozen `Medicine`, `StockBatch`, `SupplierOrder` and
  line dataclasses validate construction and expose business methods.
- Abstraction/polymorphism: repository and audit `Protocol` contracts allow
  SQLite or test doubles.
- SRP: entities validate, repositories persist, services coordinate, pages
  present, and bootstrap composes.
- DIP: services depend on repository/factory contracts.
- ISP: inventory and ordering have separate focused repositories/services.
- OCP/LSP: a new adapter/page can satisfy the same protocol/registry contract.

## Repository and Unit of Work patterns

`SQLiteInventoryRepository` and `SQLiteOrderRepository` contain parameterized
SQL and map rows to domain objects/DTOs. They do not commit.

`UnitOfWork.__enter__()` opens a connection and starts `BEGIN IMMEDIATE`.
Services call `commit()` only after all business and audit writes succeed.
`__exit__()` rolls back any incomplete transaction and closes the connection.
Point to receipt-conflict and audit-failure tests as proof.

## Migrations and database constraints

`apply_migrations()` discovers three-digit SQL filenames, rejects duplicates,
creates `schema_migrations`, and applies each script atomically. Explain why an
already-applied migration must not be edited. The schema reinforces domain
rules with foreign keys, checks, unique indexes and canonical dates/timestamps.

## Medicine and stock management

`InventoryService` authorizes and coordinates add/update/archive, batch creation,
stock adjustment and stock queries. `StockBatch.adjust()` rejects zero,
non-integer and overdraw changes. `adjust_stock()` also verifies that the parent
medicine is active before writing.

Usable stock is derived in `SQLiteInventoryRepository.list_stock()` as the sum
of positive batch quantities whose expiry date is today or later. OUT means 0;
LOW means greater than 0 and less than or equal to the medicine's reorder level;
otherwise it is IN_STOCK. A positive usable batch expiring within 30 days,
inclusive, produces a warning. Expired quantities remain physical history but
are excluded from usable stock.

Safe archive is a soft update. It rejects any physical quantity or nonterminal
order reference, preserving history and foreign keys.

## Supplier orders and receiving

`SupplierOrder` is an aggregate containing immutable `OrderLine` snapshots.
Creation requires an active supplier, active unique medicines, positive
quantities and integer-pence costs. Creating or progressing an order never
changes stock.

The domain transition map allows PLACED -> PROCESSING -> DISPATCHED -> RECEIVED,
plus PLACED/PROCESSING -> CANCELLED. `OrderService.transition()` refuses
RECEIVED so callers must use `receive_order()`.

Receipt requires DISPATCHED state, every persisted line exactly once, ordered
quantities, non-expired lot data and unique batch identities. One transaction
creates batches, stock movements, RECEIVED status and audit. A second receipt
fails because the order is no longer DISPATCHED.

## Authorization and audit

`UserContext.has()` uses the permission matrix in `ccp/security/auth.py`.
`Authorization.require()` raises before protected service operations. The GUI
also disables unavailable actions, but service authorization is the true
boundary. The demo context is temporary and must be replaced by authenticated,
active account context.

`AuditWriter.append()` validates action/target, serializes deterministic JSON and
writes with the caller's transaction. It deliberately does not commit.

## GUI-to-service communication

`InventoryPage` and `OrderPage` build DTO/domain drafts from dialog fields and
call services. They catch controlled domain/database errors and emit
`error_occurred`. Change signals refresh Overview and related pages.
`ModuleRegistry` lazily creates only enabled modules.

## Testing strategy

- Unit tests exercise entities, permission rules, configuration and audit data.
- Integration tests use temporary SQLite files to prove repositories, services,
  migrations, transactions, persistence and the exact acceptance workflow.
- GUI tests use pytest-qt and real services with temporary demo databases.
- CLI tests patch only the desktop boundary while exercising startup behavior.

Know the difference between a mocked unit test and the SQLite integration tests
in this project. Coverage is evidence of executed statements, not proof that all
requirements are correct.

## Practice viva questions

1. Why is usable quantity derived instead of stored on `Medicine`?
2. How does the system prevent a half-received supplier order?
3. Why are monetary values stored as integer pence?
4. What happens if audit insertion fails after a batch update?
5. Why are expired batches retained but excluded from availability?
6. Why must authorization be repeated in services when buttons are disabled?
7. How does soft archive protect order history?
8. Which constraint prevents duplicate order medicines and where is it also
   validated in Python?
9. Why is SQLite acceptable here, and when would it stop being appropriate?
10. What must Account Management provide before a normal desktop session can
    launch?
11. Why does the page 6 request example not belong in `SupplierOrder`?
12. Demonstrate how a failed receipt rolls back status, batches, movements and
    audit together.

## Practical modification exercises

1. Add a read-only `supplier_name` field to a detail DTO and update its mapping
   and tests without putting SQL in the GUI.
2. Add a new inventory search field, preserving parameterized SQL and existing
   query behavior.
3. Add a permission and explain every layer that must change.
4. Write a failing test for an illegal status transition, then explain why the
   database remains unchanged.
5. Add a migration for a future table using the next agreed number and prove an
   old database upgrades safely.
6. Add a service operation for an approved stock deduction with authorization,
   movement, audit and rollback tests.
7. Change the expiry-warning configuration from 30 to 14 days and identify
   which boundary tests must change.

