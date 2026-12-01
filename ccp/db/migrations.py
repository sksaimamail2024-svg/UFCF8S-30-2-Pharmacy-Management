"""Small, deterministic migration runner for the local SQLite database."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3


_MIGRATION_PATTERN = re.compile(r"^(?P<version>\d{3})_(?P<name>[a-z0-9_]+)\.sql$")
_DEFAULT_MIGRATIONS = Path(__file__).with_name("migrations")


def _migration_files(directory: Path) -> list[tuple[int, str, Path]]:
    migrations: list[tuple[int, str, Path]] = []
    seen_versions: set[int] = set()
    for path in sorted(directory.glob("*.sql")):
        match = _MIGRATION_PATTERN.fullmatch(path.name)
        if match is None:
            raise ValueError(f"invalid migration filename: {path.name}")
        version = int(match.group("version"))
        if version in seen_versions:
            raise ValueError(f"duplicate migration version: {version}")
        seen_versions.add(version)
        migrations.append((version, match.group("name"), path))
    return migrations


def _ensure_migration_table(connection: sqlite3.Connection) -> None:
    exists = connection.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = 'schema_migrations'
        """
    ).fetchone()
    if exists is not None:
        return
    if connection.in_transaction:
        raise RuntimeError(
            "migrations cannot start inside a caller-owned transaction"
        )
    connection.executescript(
        """
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            applied_at TEXT NOT NULL
        );
        COMMIT;
        """
    )


def current_schema_version(connection: sqlite3.Connection) -> int:
    exists = connection.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = 'schema_migrations'
        """
    ).fetchone()
    if exists is None:
        return 0
    row = connection.execute(
        "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
    ).fetchone()
    return int(row[0])


def _quote_sql_text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def apply_migrations(
    connection: sqlite3.Connection,
    migrations_directory: Path | None = None,
) -> int:
    """Apply each pending migration atomically and return the schema version."""

    if connection.in_transaction:
        raise RuntimeError(
            "migrations cannot run inside a caller-owned transaction"
        )
    directory = migrations_directory or _DEFAULT_MIGRATIONS
    _ensure_migration_table(connection)
    applied = {
        int(row[0])
        for row in connection.execute("SELECT version FROM schema_migrations")
    }
    for version, name, path in _migration_files(directory):
        if version in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{sql}\n"
            "INSERT INTO schema_migrations(version, name, applied_at) VALUES ("
            f"{version}, {_quote_sql_text(name)}, {_quote_sql_text(timestamp)}"
            ");\nCOMMIT;"
        )
        try:
            connection.executescript(script)
        except sqlite3.Error:
            if connection.in_transaction:
                connection.rollback()
            raise
        applied.add(version)
    return max(applied, default=0)

