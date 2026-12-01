from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

import app
from ccp.config import AppConfig
from ccp.domain import Role, ValidationError


def test_cli_initializes_normal_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database = tmp_path / "application.db"
    monkeypatch.setattr(
        sys, "argv", ["app.py", "--database", str(database)]
    )

    result = app.main()
    output = capsys.readouterr()

    assert result == 0
    assert database.exists()
    assert "initialized in normal mode" in output.out
    assert output.err == ""


def test_cli_reports_invalid_demo_destination_without_touching_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database = tmp_path / "production.db"
    monkeypatch.setattr(
        sys,
        "argv",
        ["app.py", "--demo", "--database", str(database)],
    )

    result = app.main()
    output = capsys.readouterr()

    assert result == 1
    assert not database.exists()
    assert output.out == ""
    assert "startup failed" in output.err


def test_cli_can_initialize_demo_without_opening_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database = tmp_path / "application_demo.db"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "app.py",
            "--demo",
            "--initialize-only",
            "--database",
            str(database),
        ],
    )

    result = app.main()
    output = capsys.readouterr()

    assert result == 0
    assert database.exists()
    assert "initialized in demo mode" in output.out


def test_cli_launches_demo_desktop_with_stock_manager_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = tmp_path / "launch_demo.db"
    captured: dict[str, object] = {}

    def fake_run_desktop(container, context) -> int:
        captured["container"] = container
        captured["context"] = context
        return 0

    monkeypatch.setattr(app, "run_desktop", fake_run_desktop)
    monkeypatch.setattr(
        sys,
        "argv",
        ["app.py", "--demo", "--database", str(database)],
    )

    assert app.main() == 0
    assert captured["context"].role is Role.STOCK_MANAGER


def test_cli_controls_demo_session_lookup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database = tmp_path / "session_demo.db"

    class FailingSessions:
        def context_for(self, role):
            raise ValidationError("demo session unavailable")

    container = SimpleNamespace(
        config=AppConfig(database, demo_mode=True),
        development_sessions=FailingSessions(),
    )
    monkeypatch.setattr(app, "bootstrap_application", lambda config: container)
    monkeypatch.setattr(
        sys,
        "argv",
        ["app.py", "--demo", "--database", str(database)],
    )

    result = app.main()
    output = capsys.readouterr()

    assert result == 1
    assert output.out == ""
    assert "demo session unavailable" in output.err


def test_cli_controls_desktop_runner_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    database = tmp_path / "runner_demo.db"
    monkeypatch.setattr(
        app,
        "run_desktop",
        lambda container, context: (_ for _ in ()).throw(
            RuntimeError("Qt startup failed")
        ),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["app.py", "--demo", "--database", str(database)],
    )

    result = app.main()
    output = capsys.readouterr()

    assert result == 1
    assert output.out == ""
    assert "Qt startup failed" in output.err
