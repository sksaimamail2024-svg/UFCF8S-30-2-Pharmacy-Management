from datetime import datetime, timezone
import math

import pytest

from ccp.domain import Role, ValidationError
from ccp.security import UserContext
from ccp.services.audit import AuditWriter, to_utc_text


class ConnectionThatMustNotWrite:
    def execute(self, *args, **kwargs):
        raise AssertionError("invalid audit data must be rejected before SQL")


def test_utc_text_rejects_non_datetime() -> None:
    with pytest.raises(ValidationError, match="must be a datetime"):
        to_utc_text("invalid")  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_audit_detail_rejects_non_finite_numbers(value: float) -> None:
    writer = AuditWriter(
        ConnectionThatMustNotWrite(),  # type: ignore[arg-type]
        clock=lambda: datetime(2027, 1, 1, tzinfo=timezone.utc),
    )
    context = UserContext(1, Role.STOCK_MANAGER)

    with pytest.raises(ValidationError, match="JSON serializable"):
        writer.append(
            context,
            "TEST",
            "medicine",
            1,
            {"invalid_number": value},
        )
