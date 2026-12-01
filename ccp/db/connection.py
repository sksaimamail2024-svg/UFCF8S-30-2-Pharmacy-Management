"""SQLite connection configuration shared by repositories."""

from __future__ import annotations

from pathlib import Path
import sqlite3


def connect_database(database_path: Path) -> sqlite3.Connection:
    """Open a configured SQLite connection and enforce referential integrity."""

    resolved_path = database_path.expanduser().resolve()
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(resolved_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        connection.close()
        raise RuntimeError("SQLite foreign-key enforcement could not be enabled")
    return connection

