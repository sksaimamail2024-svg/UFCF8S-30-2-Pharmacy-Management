"""Append-only audit records written inside the caller's transaction."""

from __future__ import annotations

from collections.abc import Mapping
import json
import sqlite3
from typing import Any, Protocol

from ccp.db.time import Clock, to_utc_text, utc_now
from ccp.domain import ValidationError
from ccp.security import UserContext


class AuditSink(Protocol):
    def append(
        self,
        context: UserContext,
        action: str,
        target_type: str,
        target_id: int,
        detail: Mapping[str, Any] | None = None,
    ) -> None: ...


class AuditWriter:
    """Write a structured audit event without committing the transaction."""

    def __init__(self, connection: sqlite3.Connection, clock: Clock = utc_now) -> None:
        self._connection = connection
        self._clock = clock

    def append(
        self,
        context: UserContext,
        action: str,
        target_type: str,
        target_id: int,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        action_text = action.strip() if isinstance(action, str) else ""
        target_text = target_type.strip() if isinstance(target_type, str) else ""
        if not action_text:
            raise ValidationError("audit action is required")
        if not target_text:
            raise ValidationError("audit target type is required")
        if isinstance(target_id, bool) or not isinstance(target_id, int) or target_id <= 0:
            raise ValidationError("audit target id must be a positive integer")
        try:
            detail_json = json.dumps(
                dict(detail or {}),
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as error:
            raise ValidationError("audit detail must be JSON serializable") from error
        self._connection.execute(
            """
            INSERT INTO audit_log(
                actor_id, action, target_type, target_id, occurred_at, detail
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                context.user_id,
                action_text,
                target_text,
                target_id,
                to_utc_text(self._clock()),
                detail_json,
            ),
        )

