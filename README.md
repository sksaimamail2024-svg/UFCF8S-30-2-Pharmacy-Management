# Crossroads Community Pharmacy Management System

This directory contains the first implementation increment for the desktop application. The approved design baseline is being implemented incrementally so that each part can be reviewed, explained, and tested before the next part begins.

## Requirements

- Windows
- Python 3.13.5

## Activate the environment

From PowerShell in this directory:

```powershell
.\.venv\Scripts\Activate.ps1
```

## Install the dependencies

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

Initialize the normal application database and composition root:

```powershell
python app.py
```

Initialize the explicitly designated fictional demo database and temporary role sessions:

```powershell
python app.py --demo
```

An alternative database can be supplied with `--database PATH`. Demo mode refuses paths whose filename does not contain `demo`, and it refuses to load fixtures into a non-empty business database. Use `--initialize-only` with demo mode to prepare its database without opening the window.

## Run tests

After tests have been added:

```powershell
python -m pytest
```

For measured coverage:

```powershell
python -m pytest --cov=ccp --cov-report=term-missing
```

## Current scope

- Development environment: configured and verified
- Source package: `ccp`
- Configuration and validated domain types: implemented
- Role and permission foundation: implemented
- SQLite connection, Unit of Work, and schema migration 001: implemented
- Transactional audit writer: implemented
- SQLite inventory repository: implemented
- Inventory service: medicine creation, reading, updating, safe archiving,
  batch creation, stock adjustment, stock/expiry queries and filtering
- Automated unit and integration tests: implemented for the current scope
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
- Other group modules: visibly disabled and not presented as completed
- Git/GitHub: intentionally not initialized or used
