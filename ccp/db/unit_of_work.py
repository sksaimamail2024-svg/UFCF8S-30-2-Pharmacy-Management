"""Explicit SQLite transaction boundary for business operations."""

from __future__ import annotations

from collections.abc import Callable
import sqlite3
from types import TracebackType


ConnectionFactory = Callable[[], sqlite3.Connection]


class UnitOfWork:
    """Own one connection and one explicit transaction."""

    def __init__(self, connection_factory: ConnectionFactory) -> None:
        self._connection_factory = connection_factory
        self._connection: sqlite3.Connection | None = None
        self._completed = False

    @property
    def connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("unit of work has not been entered")
        return self._connection

    def __enter__(self) -> "UnitOfWork":
        if self._connection is not None:
            raise RuntimeError("unit of work cannot be entered twice")
        self._connection = self._connection_factory()
        try:
            self._connection.execute("BEGIN IMMEDIATE")
        except Exception:
            self._connection.close()
            self._connection = None
            raise
        return self

    def commit(self) -> None:
        if self._completed:
            raise RuntimeError("unit of work has already completed")
        self.connection.commit()
        self._completed = True

    def rollback(self) -> None:
        if self._completed:
            raise RuntimeError("unit of work has already completed")
        self.connection.rollback()
        self._completed = True

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._connection is None:
            return
        try:
            if not self._completed:
                self._connection.rollback()
        finally:
            self._connection.close()
            self._connection = None

