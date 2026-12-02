# CCP PMS Team Integration Guide

This guide describes the implemented shared foundation, Inventory Management,
and Supplier Order Management code. It does not claim that the remaining group
modules are complete.

## A. Development environment

The verified development environment is Windows with Python 3.13.5, PySide6
6.12.0, SQLite 3.49.1, pytest 9.2.0, pytest-qt 4.5.0 and pytest-cov 7.1.0.

From the project directory, create or select `.venv` as the PyCharm project
interpreter and install the pinned packages:

```powershell
cd "D:\saima group project\Project"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Launch the fictional demonstration environment with:

```powershell
.\.venv\Scripts\python.exe app.py --demo
```

Initialize the normal database without a desktop session with:

```powershell
.\.venv\Scripts\python.exe app.py --initialize-only
```

The normal desktop deliberately requires the future Account module to provide
an authenticated `UserContext`. Run all automated tests with:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest
```

## B. Architecture overview

`app.py` parses startup options and calls
`ccp.bootstrap.bootstrap_application()`. The bootstrap function applies schema
migrations, optionally loads safe demo fixtures, and injects SQLite repository
adapters, Unit of Work factories, authorization and audit writers into
`InventoryService` and `OrderService`. It returns an `ApplicationContainer`.

The dependency direction is:

```text
PySide6 pages/dialogs -> services -> repository protocols -> SQLite adapters
                              |-> Authorization
                              |-> UnitOfWork -> AuditWriter
```

- `ccp/domain/` contains validated entities and enums with no Qt or SQLite
  dependency.
- `ccp/services/` enforces authorization, coordinates business rules and owns
  transaction-level workflows.
- `ccp/repositories/` defines repository protocols and their parameterized
  SQLite implementations.
- `ccp/db/` owns connections, migrations, timestamps and `UnitOfWork`.
- `ccp/security/` contains `UserContext`, the role-permission matrix and
  `Authorization`.
- `ccp/ui/` contains the shell, registry, overview, inventory and order pages.
- `tests/unit`, `tests/integration` and `tests/gui` provide isolated proof at
  different levels.

`ModuleRegistry.register(key, label, factory, enabled=True)` stores page
factories. `MainWindow.navigate(key)` creates each registered page lazily and
keeps it in the shared `QStackedWidget`.

## C. Adding a new application component

1. Add validated domain objects to `ccp/domain/` only when the module needs
   shared business data. Keep Qt and SQL out of these objects.
2. Define a focused repository `Protocol` in `ccp/repositories/` and implement
   a SQLite adapter whose constructor accepts a `sqlite3.Connection`.
3. Add a service in `ccp/services/`. Accept repository and Unit of Work
   factories through the constructor. Public protected methods must call
   `Authorization.require(context, Permission.X)` before reading or writing.
4. For a business write, open one Unit of Work, perform every related write and
   audit append, then call `unit_of_work.commit()`. An exception must leave the
   context without a commit so `UnitOfWork.__exit__()` rolls back.
5. Add the service to `ApplicationContainer` and construct it in
   `bootstrap_application()`.
6. Add a `QWidget` page in `ccp/ui/`. The page calls services rather than SQL,
   emits a controlled error signal, and updates its action states from the
   current permission and selected record.
7. Register the page in `MainWindow._default_registry()` with a factory and an
   appropriate permission check. Connect shared refresh signals when its writes
   affect another view.
8. Add domain/unit tests, SQLite integration tests, GUI tests with `qtbot`, and
   an application-composition test.

Do not enable a navigation item until its page factory is functional. Disabled
items truthfully identify teammate modules that are not integrated yet.

## D. Shared database

`AppConfig.database_path` selects the SQLite file. The defaults are
`data/ccp_pms.db` and the separate `data/ccp_pms_demo.db`. Tests always use
temporary files.

Implemented tables are:

- `users`: shared identity and role reference (credentials are not implemented).
- `medicines`: catalogue, restriction flag, reorder threshold and soft archive.
- `stock_batches`: lot, expiry and physical quantity for one medicine.
- `suppliers`: active supplier reference data.
- `supplier_orders` and `order_lines`: supplier, creator, lifecycle and price
  snapshots in integer pence.
- `stock_movements`: signed batch changes, actor, reason and optional order line.
- `audit_log`: actor/action/target/timestamp/JSON detail.
- `schema_migrations` and `fixture_loads`: schema and demo-fixture history.

`connect_database()` enables foreign keys and a five-second busy timeout on
every connection. Foreign keys restrict deletion of referenced records. Domain
and database checks prevent blank required text, negative quantities, invalid
roles/statuses and malformed stored dates/timestamps. Unique indexes protect
medicine name/dosage and batch lot identity.

Migration files live under `ccp/db/migrations/` and must use a unique
three-digit prefix such as `003_requests.sql`. Never edit a migration that may
already have been applied. Agree the next number with the group, add a new
migration, and test both an empty database and an existing database upgraded
from the previous version. Migration SQL is applied atomically and recorded in
`schema_migrations`.

Every multi-write business operation uses `UnitOfWork`, which starts
`BEGIN IMMEDIATE`. Repositories never commit. Services commit only after the
business writes and audit entry succeed.

Future tables should reference `medicines.id` and `users.id`, never duplicated
names. Do not write stock quantities directly: use an agreed service operation
that creates the corresponding movement and audit records.

## E. Account and User Management

`UserContext(user_id: int, role: Role)` is the current service input.
`PermissionPolicy.allows()` maps the five roles to `Permission` values, and
`Authorization.require()` raises `AuthorizationError` when access is denied.
Inventory and order services repeat authorization even when the GUI hides or
disables an action.

`DevelopmentSessionProvider` is available only for a safely named demo
database and looks up fictional active users. It is not authentication. The
Account component must authenticate a real user, verify that the account is
active, and supply a trustworthy `UserContext` to `run_desktop()` and all
services. It should own password hashing, login/logout, account lifecycle and
session invalidation. Do not let user-supplied role strings construct trusted
contexts.

## F. User Request Handling

The future Requests component can call
`InventoryService.list_stock(context, InventoryQuery(...))` to search active
medicines and inspect usable quantities/status. It can call
`get_medicine(context, medicine_id)` for catalogue details.

The assessment example containing pharmacy name, postcode, requested medicine,
quantity and comments is a request record, not an external supplier purchase.
It therefore belongs to User Request Handling and needs its own agreed request
entity/table, status lifecycle and permissions. The current code must not be
misrepresented as supporting that workflow. A later coordinator may translate
an approved request into a supplier order through `OrderService.create_order()`.

Request records should store stable `medicine_id` when a catalogue entry exists.
For a genuinely new medicine, preserve the requested text separately until a
Stock Manager creates or links an approved catalogue record. Audit the workflow
without placing sensitive personal content in generic audit JSON.

## G. Prescription and Patient Verification

The future module can read `Medicine.restricted` through `get_medicine()` and
read availability through `list_stock()`. Restricted medicine approval and
patient verification do not yet exist.

There is intentionally no dispensing API. The team must design one that checks
the authenticated role and Lead Pharmacist approval, selects a usable batch,
prevents a negative result, writes a negative `stock_movement`, writes an audit
record and commits all changes atomically. Direct repository or SQL quantity
updates would bypass these guarantees.

## H. Payment and Billing

`OrderService.list_orders(context, OrderQuery(...))` returns order summaries,
including `total_pence`. `get_order(context, order_id)` returns the order lines;
each `OrderLine` exposes `medicine_id`, `quantity`, `unit_cost_pence` and
`subtotal_pence()`. `SupplierOrder.total_pence()` derives the complete total.

All new monetary values should remain integer pence. Future invoice/payment
tables can reference stable order and medicine identifiers, but Finance-owned
records and payment workflows are not currently implemented.

## I. Reporting

Existing services expose medicines, current calculated stock, batches and
supplier orders. Stock movements and audit events are stored but do not yet
have approved reporting service interfaces. Add read-only query DTOs and
repository methods rather than importing SQLite into a report GUI. Reporting
must respect permissions and avoid exposing sensitive future patient data.

Relevant sources are `medicines`, `stock_batches`, `stock_movements`,
`supplier_orders`, `order_lines` and `audit_log`. Expired quantities must not be
reported as usable stock.

## J. Complaint Management

Complaint records may reference `medicines.id` and the authenticated
`users.id` for assignment/ownership. The component needs its own schema,
permissions, service and audit-safe detail policy. Patient allegations and
medical content must not be copied into generic inventory audit details.

## K. Integration limitations

- Accounts, requests, prescriptions, billing, reports and complaints are not
  implemented and remain disabled in navigation.
- Demo users are fictional and the application has no production login.
- Active-account/session validation must be supplied by Account Management.
- No dispensing, request, payment, report-export or complaint service exists.
- Stock movements and audit logs need approved read services for reporting.
- SQLite is suitable for the current single-desktop deployment. Do not share
  the file over a network; reassess deployment/persistence for multi-PC use.
- Full supplier receipt is the approved policy; partial deliveries are not
  supported.
- Supplier orders are manually recorded; no external supplier API exists.

