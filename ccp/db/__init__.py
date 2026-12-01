"""SQLite connection and migration infrastructure."""

from ccp.db.connection import connect_database
from ccp.db.migrations import apply_migrations, current_schema_version
from ccp.db.unit_of_work import ConnectionFactory, UnitOfWork

__all__ = [
    "ConnectionFactory",
    "UnitOfWork",
    "apply_migrations",
    "connect_database",
    "current_schema_version",
]


