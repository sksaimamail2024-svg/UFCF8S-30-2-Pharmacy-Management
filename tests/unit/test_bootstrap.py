from pathlib import Path

import pytest

import ccp.bootstrap as bootstrap_module
import ccp.demo as demo_module
from ccp.config import AppConfig


class FakeConnection:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def test_bootstrap_closes_connection_when_migration_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connection = FakeConnection()
    monkeypatch.setattr(
        bootstrap_module, "connect_database", lambda path: connection
    )
    monkeypatch.setattr(
        bootstrap_module,
        "apply_migrations",
        lambda supplied: (_ for _ in ()).throw(RuntimeError("migration failed")),
    )

    with pytest.raises(RuntimeError, match="migration failed"):
        bootstrap_module.bootstrap_application(
            AppConfig(tmp_path / "application.db")
        )

    assert connection.closed is True


def test_demo_loader_closes_connection_when_migration_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connection = FakeConnection()
    monkeypatch.setattr(demo_module, "connect_database", lambda path: connection)
    monkeypatch.setattr(
        demo_module,
        "apply_migrations",
        lambda supplied: (_ for _ in ()).throw(RuntimeError("migration failed")),
    )

    with pytest.raises(RuntimeError, match="migration failed"):
        demo_module.load_demo_fixtures(
            AppConfig(tmp_path / "safe_demo.db", demo_mode=True)
        )

    assert connection.closed is True

