from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from ccp.bootstrap import bootstrap_application
from ccp.config import AppConfig
from ccp.db import apply_migrations, connect_database, current_schema_version
from ccp.demo import DevelopmentSessionProvider, load_demo_fixtures
from ccp.domain import Role, StockStatus, ValidationError


TODAY = date(2027, 3, 1)
NOW = datetime(2027, 3, 1, 8, 0, tzinfo=timezone.utc)


def _demo_config(tmp_path: Path) -> AppConfig:
    return AppConfig(tmp_path / "ccp_pms_demo.db", demo_mode=True)


def _count(path: Path, table: str) -> int:
    connection = connect_database(path)
    value = int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    connection.close()
    return value


def test_demo_fixtures_load_once_with_expected_scenarios(tmp_path: Path) -> None:
    config = _demo_config(tmp_path)

    first = load_demo_fixtures(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )
    second = load_demo_fixtures(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )

    assert first is True
    assert second is False
    assert _count(config.database_path, "users") == 5
    assert _count(config.database_path, "suppliers") == 2
    assert _count(config.database_path, "medicines") == 5
    assert _count(config.database_path, "stock_batches") == 4
    assert _count(config.database_path, "stock_movements") == 4
    assert _count(config.database_path, "supplier_orders") == 3
    assert _count(config.database_path, "order_lines") == 3
    assert _count(config.database_path, "fixture_loads") == 1
    assert _count(config.database_path, "audit_log") == 1

    connection = connect_database(config.database_path)
    statuses = {
        row[0] for row in connection.execute("SELECT status FROM supplier_orders")
    }
    detail = connection.execute(
        "SELECT action, occurred_at FROM audit_log"
    ).fetchone()
    connection.close()

    assert statuses == {"PLACED", "PROCESSING", "DISPATCHED"}
    assert tuple(detail) == (
        "DEMO_FIXTURES_LOADED",
        "2027-03-01T08:00:00+00:00",
    )


@pytest.mark.parametrize(
    "config",
    [
        AppConfig(Path("ordinary.db"), demo_mode=False),
        AppConfig(Path("ordinary.db"), demo_mode=True),
    ],
)
def test_demo_loader_requires_explicit_safe_destination(config: AppConfig) -> None:
    with pytest.raises(ValidationError):
        load_demo_fixtures(config, clock=lambda: NOW, date_provider=lambda: TODAY)


def test_demo_loader_refuses_nonempty_business_database(tmp_path: Path) -> None:
    config = _demo_config(tmp_path)
    connection = connect_database(config.database_path)
    apply_migrations(connection)
    connection.execute(
        "INSERT INTO users(username, role) VALUES ('existing.user', 'SYSTEM_MANAGER')"
    )
    connection.commit()
    connection.close()

    with pytest.raises(ValidationError, match="empty business database"):
        load_demo_fixtures(config, clock=lambda: NOW, date_provider=lambda: TODAY)

    assert _count(config.database_path, "users") == 1
    assert _count(config.database_path, "fixture_loads") == 0


def test_invalid_demo_bootstrap_does_not_create_or_change_target(
    tmp_path: Path,
) -> None:
    missing_target = tmp_path / "production.db"

    with pytest.raises(ValidationError, match="filename"):
        bootstrap_application(AppConfig(missing_target, demo_mode=True))

    assert not missing_target.exists()

    existing_target = tmp_path / "existing.db"
    existing_target.write_bytes(b"unchanged sentinel")

    with pytest.raises(ValidationError, match="filename"):
        bootstrap_application(AppConfig(existing_target, demo_mode=True))

    assert existing_target.read_bytes() == b"unchanged sentinel"


def test_development_sessions_are_demo_only_and_role_specific(
    tmp_path: Path,
) -> None:
    config = _demo_config(tmp_path)
    load_demo_fixtures(config, clock=lambda: NOW, date_provider=lambda: TODAY)
    provider = DevelopmentSessionProvider(config)

    stock_manager = provider.context_for(Role.STOCK_MANAGER)
    finance = provider.context_for(Role.FINANCE_MANAGER)

    assert stock_manager.role is Role.STOCK_MANAGER
    assert finance.role is Role.FINANCE_MANAGER
    assert stock_manager.user_id != finance.user_id
    with pytest.raises(ValidationError):
        DevelopmentSessionProvider(
            AppConfig(tmp_path / "ccp_pms.db", demo_mode=False)
        )


def test_normal_bootstrap_initializes_schema_without_demo_data(
    tmp_path: Path,
) -> None:
    config = AppConfig(tmp_path / "ccp_pms.db", demo_mode=False)

    container = bootstrap_application(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )

    connection = connect_database(config.database_path)
    version = current_schema_version(connection)
    user_count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    connection.close()

    assert version == 2
    assert user_count == 0
    assert container.development_sessions is None


def test_demo_bootstrap_wires_services_and_is_repeatable(tmp_path: Path) -> None:
    config = _demo_config(tmp_path)

    first = bootstrap_application(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )
    second = bootstrap_application(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )
    context = first.development_sessions.context_for(Role.STOCK_MANAGER)  # type: ignore[union-attr]
    stock_rows = first.inventory_service.list_stock(context)
    orders = second.order_service.list_orders(context)

    assert len(stock_rows) == 5
    assert {row.status for row in stock_rows} == {
        StockStatus.OUT,
        StockStatus.LOW,
        StockStatus.IN_STOCK,
    }
    assert any(row.expired_batch_count == 1 for row in stock_rows)
    assert len(orders) == 3
    assert _count(config.database_path, "fixture_loads") == 1
