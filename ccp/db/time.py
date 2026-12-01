"""Canonical UTC time helpers used by persistence and audit code."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from ccp.domain import ValidationError


Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_utc_text(value: datetime) -> str:
    if not isinstance(value, datetime):
        raise ValidationError("timestamp must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValidationError("timestamp must include a timezone")
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")

