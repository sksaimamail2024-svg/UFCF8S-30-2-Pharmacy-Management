# Testing Evidence Index

All evidence in this directory was generated from actual local execution. No Git
or contribution evidence is synthesized.

## Automated

- `automated/test_results.txt`: complete verbose pytest and terminal coverage
  output from the final run.
- `automated/pytest-results.xml`: machine-readable JUnit report. It records 147
  tests, 0 failures, 0 errors and 0 skipped.
- `coverage/html/index.html`: browsable statement-coverage report from the same
  final run.

## Manual and visual

- `manual/MANUAL_TEST_RECORD.md`: visual checks, automated acceptance-workflow
  distinction and the portfolio screenshot checklist.
- `screenshots/01-dashboard.png` through `17-stock-after-receipt.png`: real
  Windows Qt captures from an isolated fictional demo database.

The `evidence_capture_demo*.db` files are isolated fictional databases created
only while recapturing screenshots during visual QA. They contain no real
patient, staff or supplier data and are not required for application operation.

## Reproduce

```powershell
New-Item -ItemType Directory -Force evidence\automated, evidence\coverage
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -v --cov=ccp `
  --cov-report=term-missing `
  --cov-report=html:evidence/coverage/html `
  --junitxml=evidence/automated/pytest-results.xml 2>&1 |
  Tee-Object -FilePath evidence\automated\test_results.txt
```

