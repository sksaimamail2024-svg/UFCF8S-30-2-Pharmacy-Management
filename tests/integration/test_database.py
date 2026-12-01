from pathlib import Path
import sqlite3

import pytest

from ccp.db import apply_migrations, connect_database, current_schema_version


@pytest.fixture
def database(tmp_path: Path) -> sqlite3.Connection:
    connection = connect_database(tmp_path / "test.db")
    apply_migrations(connection)
    yield connection
    connection.close()


def test_migration_creates_expected_schema(database: sqlite3.Connection) -> None:
    tables = {
        row[0]
        for row in database.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }

    assert {
        "users",
        "medicines",
        "stock_batches",
        "suppliers",
        "supplier_orders",
        "order_lines",
        "stock_movements",
        "audit_log",
        "fixture_loads",
        "schema_migrations",
    } <= tables
    assert current_schema_version(database) == 2


def test_migration_is_idempotent(database: sqlite3.Connection) -> None:
    assert apply_migrations(database) == 2
    count = database.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    assert count == 2


def test_schema_version_query_does_not_commit_caller_transaction(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO users(username, role) VALUES ('pending.user', 'STOCK_MANAGER')"
    )

    assert database.in_transaction is True
    assert current_schema_version(database) == 2
    assert database.in_transaction is True

    database.rollback()
    count = database.execute(
        "SELECT COUNT(*) FROM users WHERE username = 'pending.user'"
    ).fetchone()[0]
    assert count == 0


def test_migrations_reject_caller_owned_transaction(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO users(username, role) VALUES ('pending.user', 'STOCK_MANAGER')"
    )

    with pytest.raises(RuntimeError, match="caller-owned transaction"):
        apply_migrations(database)

    database.rollback()


def test_failed_migration_rolls_back_its_schema_changes(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_broken.sql").write_text(
        "CREATE TABLE partial_write (id INTEGER);\nTHIS IS INVALID SQL;",
        encoding="utf-8",
    )
    connection = connect_database(tmp_path / "broken.db")

    with pytest.raises(sqlite3.Error):
        apply_migrations(connection, migrations)

    table = connection.execute(
        "SELECT name FROM sqlite_master WHERE name = 'partial_write'"
    ).fetchone()
    migration_count = connection.execute(
        "SELECT COUNT(*) FROM schema_migrations"
    ).fetchone()[0]
    connection.close()

    assert table is None
    assert migration_count == 0


def test_foreign_keys_are_enabled(database: sqlite3.Connection) -> None:
    assert database.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    with pytest.raises(sqlite3.IntegrityError):
        database.execute(
            """
            INSERT INTO stock_batches(medicine_id, lot, expiry_date, quantity)
            VALUES (999, 'LOT-X', '2027-01-01', 1)
            """
        )


def test_case_insensitive_medicine_duplicate_is_rejected(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        """
        INSERT INTO medicines(name, dosage, purpose, restricted, reorder_level)
        VALUES ('Aspirin', '75 mg', 'Pain relief', 0, 10)
        """
    )

    with pytest.raises(sqlite3.IntegrityError):
        database.execute(
            """
            INSERT INTO medicines(name, dosage, purpose, restricted, reorder_level)
            VALUES ('aspirin', '75 MG', 'Duplicate', 0, 10)
            """
        )


@pytest.mark.parametrize("expiry", ["not-a-date", "2027-02-30", "2027-1-1"])
def test_invalid_batch_date_is_rejected(
    database: sqlite3.Connection, expiry: str
) -> None:
    medicine_id = database.execute(
        """
        INSERT INTO medicines(name, dosage, purpose, restricted, reorder_level)
        VALUES ('Medicine A', '10 mg', 'Demo', 0, 5)
        RETURNING id
        """
    ).fetchone()[0]

    with pytest.raises(sqlite3.IntegrityError):
        database.execute(
            """
            INSERT INTO stock_batches(medicine_id, lot, expiry_date, quantity)
            VALUES (?, 'LOT-1', ?, 4)
            """,
            (medicine_id, expiry),
        )


def test_invalid_json_audit_detail_is_rejected(
    database: sqlite3.Connection,
) -> None:
    user_id = database.execute(
        "INSERT INTO users(username, role) VALUES ('stock.manager', 'STOCK_MANAGER') RETURNING id"
    ).fetchone()[0]

    with pytest.raises(sqlite3.IntegrityError):
        database.execute(
            """
            INSERT INTO audit_log(
                actor_id, action, target_type, target_id, occurred_at, detail
            ) VALUES (?, 'CREATE', 'medicine', 1, '2026-12-01T10:00:00+00:00', 'invalid')
            """,
            (user_id,),
        )


@pytest.mark.parametrize(
    "occurred_at",
    ["invalid", "2026-12-01T10:00:00+01:00", "2026-12-01 10:00:00"],
)
def test_audit_timestamp_requires_canonical_utc(
    database: sqlite3.Connection, occurred_at: str
) -> None:
    user_id = database.execute(
        "INSERT INTO users(username, role) VALUES ('auditor', 'SYSTEM_MANAGER') RETURNING id"
    ).fetchone()[0]

    with pytest.raises(sqlite3.IntegrityError):
        database.execute(
            """
            INSERT INTO audit_log(
                actor_id, action, target_type, target_id, occurred_at, detail
            ) VALUES (?, 'CREATE', 'medicine', 1, ?, '{}')
            """,
            (user_id, occurred_at),
        )


def test_database_persists_between_connections(tmp_path: Path) -> None:
    path = tmp_path / "persistent.db"
    first = connect_database(path)
    apply_migrations(first)
    first.execute(
        "INSERT INTO users(username, role) VALUES ('system.manager', 'SYSTEM_MANAGER')"
    )
    first.commit()
    first.close()

    second = connect_database(path)
    row = second.execute("SELECT username FROM users").fetchone()
    second.close()

    assert row[0] == "system.manager"

