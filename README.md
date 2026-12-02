# Crossroads Community Pharmacy Management System

This project is the shared desktop foundation plus the implemented Inventory
Management and Supplier Order Management contribution for the UWE Bristol
Advanced Software Development module (UFCF8S-30-2), academic year 2026-2027.
It is a group project and does not claim that teammate-owned modules are complete.

## Requirements

- Windows and Python 3.13.5
- PySide6 6.12.0 and SQLite
- pytest, pytest-qt and pytest-cov

## PyCharm and virtual environment setup

Open this directory as the PyCharm project, then select
`.venv\Scripts\python.exe` as the project interpreter. From PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

If `.venv` does not exist, create it first with `python -m venv .venv`.

## Install dependencies

```powershell
python -m pip install -r requirements.txt
```

## Check the installed tools

```powershell
python --version
python -c "import PySide6; print(PySide6.__version__)"
python -m pytest --version
```

## Run the application

Initialize the normal database and composition root:

```powershell
python app.py --initialize-only
```

Launch the functional desktop with fictional demo data and a temporary Stock
Manager development session:

```powershell
python app.py --demo
```

An alternative database can be supplied with `--database PATH`. Demo mode
refuses filenames that do not contain `demo` and refuses to seed a nonempty
business database. Normal desktop launch awaits genuine Account-module
authentication; `--demo` is not production login.

## Run tests

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest
```

For measured coverage:

```powershell
python -m pytest --cov=ccp --cov-report=term-missing --cov-report=html
```

The HTML report is written to `htmlcov/index.html`. Genuine final test outputs
are stored under `evidence/automated/` and `evidence/coverage/` after the evidence
command is run.

## Architecture

The project is a modular monolith. PySide6 pages call application services;
services enforce permissions and business rules; repository protocols isolate
parameterized SQLite adapters; `UnitOfWork` makes business and audit writes
atomic. `bootstrap_application()` is the dependency-injection composition root.

```text
app.py
ccp/domain/        validated entities and enums
ccp/services/      inventory, orders and audit coordination
ccp/repositories/  repository protocols and SQLite adapters
ccp/db/            connections, migrations, time and Unit of Work
ccp/security/      roles, permissions and UserContext
ccp/ui/            shell, registry, dashboard, inventory and orders
tests/             unit, integration and GUI tests
docs/              design and integration/revision documentation
evidence/          genuine automated/manual/visual evidence
```

## Completed contribution

- Development environment: configured and verified
- Source package: `ccp`
- Configuration and validated domain types: implemented
- Role and permission foundation: implemented
- SQLite connection, Unit of Work, and migrations 001-002: implemented
- Transactional audit writer: implemented
- SQLite inventory repository: implemented
- Inventory service: medicine creation, reading, updating, safe archiving,
  batch creation, stock adjustment, stock/expiry queries and filtering
- Automated unit, integration, GUI, CLI, transaction and end-to-end tests
- Supplier order repository and service: implemented
- Supplier order creation, querying, status tracking and cancellation: implemented
- Full supplier receipt with atomic batch creation and stock movements: implemented
- Order and receipt audit logging and rollback behavior: implemented
- Application bootstrap and dependency composition: implemented
- Safe, repeatable fictional demonstration fixtures: implemented
- Temporary demo-only role sessions: implemented; must be replaced by Account module authentication
- Desktop shell, navigation and stock overview: implemented
- Inventory screen: search, status/expiry filters, catalogue and batch views implemented
- Medicine add/edit, batch creation, stock adjustment and safe archive dialogs: implemented
- Supplier Order screen: supplier/order search, status filtering, line details,
  permission-aware actions and monetary totals implemented
- Supplier Order dialogs: active-supplier multi-line entry and full dispatched-order
  receipt with lot/expiry capture implemented
- Order progress, cancellation and receipt actions integrated with inventory and
  overview refresh
- Archived-medicine adjustment protection at the service boundary
- Historical order detail remains readable after safe medicine archival
- Other group modules are visibly disabled and not presented as completed
- Git/GitHub: intentionally not initialized or used

## Database configuration

The normal database is `data/ccp_pms.db`; demo mode uses the separate
`data/ccp_pms_demo.db`. Migrations in `ccp/db/migrations/` are applied once and
recorded in `schema_migrations`. Every connection enables foreign keys. Tests
use isolated temporary databases.

## Pending group components and limitations

- Account/User Management and production authentication
- User Request Handling, including the assessment's pharmacy/postcode request
- Prescription and Patient Verification and an approved dispensing operation
- Payment/Billing, Reporting and Complaint Management
- Read services for movement/audit reporting
- Partial supplier deliveries (the approved implementation is full receipt)
- Multi-PC deployment; the current SQLite design is for one desktop process

See [Team Integration Guide](docs/TEAM_INTEGRATION_GUIDE.md),
[Assessment Compliance Review](docs/ASSESSMENT_COMPLIANCE_REVIEW.md), and
[Viva Revision Guide](docs/VIVA_REVISION_GUIDE.md). The factual final results are
in [Final Completion Report](docs/FINAL_COMPLETION_REPORT.md), with raw evidence
indexed under [evidence](evidence/README.md).
