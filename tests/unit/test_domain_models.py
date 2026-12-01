from dataclasses import FrozenInstanceError
from datetime import date, datetime, timedelta, timezone

import pytest

from ccp.domain import (
    InvalidTransitionError,
    Medicine,
    OrderLine,
    OrderStatus,
    StockBatch,
    StockRow,
    StockStatus,
    Supplier,
    SupplierOrder,
    ValidationError,
)


def test_medicine_normalizes_text() -> None:
    medicine = Medicine("  Aspirin ", " 75 mg ", " Pain relief ", 10)

    assert medicine.name == "Aspirin"
    assert medicine.dosage == "75 mg"
    assert medicine.purpose == "Pain relief"


def test_medicine_rejects_non_text_and_non_boolean_values() -> None:
    with pytest.raises(ValidationError, match="must be text"):
        Medicine(123, "75 mg", "Pain relief", 10)  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="true or false"):
        Medicine(
            "Aspirin",
            "75 mg",
            "Pain relief",
            10,
            restricted="yes",  # type: ignore[arg-type]
        )


def test_medicine_cannot_be_mutated_into_invalid_state() -> None:
    medicine = Medicine("Aspirin", "75 mg", "Pain relief", 10)

    with pytest.raises(FrozenInstanceError):
        medicine.reorder_level = -1  # type: ignore[misc]


@pytest.mark.parametrize("value", [-1, True, 1.5])
def test_medicine_rejects_invalid_reorder_level(value: object) -> None:
    with pytest.raises(ValidationError):
        Medicine("Aspirin", "75 mg", "Pain relief", value)  # type: ignore[arg-type]


def test_batch_expiry_is_valid_through_expiry_day() -> None:
    batch = StockBatch(1, "LOT-01", date(2027, 1, 10), 4)

    assert batch.is_usable(date(2027, 1, 10)) is True
    assert batch.is_usable(date(2027, 1, 11)) is False


def test_batch_adjustment_cannot_make_quantity_negative() -> None:
    batch = StockBatch(1, "LOT-01", date(2027, 1, 10), 4)

    with pytest.raises(ValidationError, match="negative"):
        batch.adjust(-5)

    assert batch.quantity == 4


def test_batch_quantity_can_change_only_through_validated_adjustment() -> None:
    batch = StockBatch(1, "LOT-01", date(2027, 1, 10), 4)

    with pytest.raises(FrozenInstanceError):
        batch.quantity = -1  # type: ignore[misc]

    batch.adjust(3)
    assert batch.quantity == 7


def test_order_calculates_integer_pence_total() -> None:
    order = SupplierOrder(
        supplier_id=1,
        created_by=2,
        lines=[OrderLine(1, 12, 150), OrderLine(2, 10, 270)],
        created_at=datetime.now(timezone.utc),
    )

    assert order.total_pence() == 4500


def test_order_rejects_duplicate_medicine_lines() -> None:
    with pytest.raises(ValidationError, match="repeat"):
        SupplierOrder(
            supplier_id=1,
            created_by=2,
            lines=[OrderLine(1, 2, 100), OrderLine(1, 3, 100)],
        )


def test_order_copies_lines_to_an_immutable_tuple() -> None:
    source_lines = [OrderLine(1, 2, 100)]
    order = SupplierOrder(1, 2, source_lines)  # type: ignore[arg-type]

    source_lines.clear()

    assert len(order.lines) == 1
    assert isinstance(order.lines, tuple)
    with pytest.raises(FrozenInstanceError):
        order.status = OrderStatus.RECEIVED  # type: ignore[misc]


def test_valid_order_status_path() -> None:
    order = SupplierOrder(1, 2, [OrderLine(1, 2, 100)])

    order.transition(OrderStatus.PROCESSING)
    order.transition(OrderStatus.DISPATCHED)
    order.transition(OrderStatus.RECEIVED)

    assert order.status is OrderStatus.RECEIVED


def test_dispatch_cannot_skip_processing() -> None:
    order = SupplierOrder(1, 2, [OrderLine(1, 2, 100)])

    with pytest.raises(InvalidTransitionError, match="PLACED.*DISPATCHED"):
        order.transition(OrderStatus.DISPATCHED)

    assert order.status is OrderStatus.PLACED


def test_terminal_order_cannot_change() -> None:
    order = SupplierOrder(
        1,
        2,
        [OrderLine(1, 2, 100)],
        status=OrderStatus.CANCELLED,
    )

    with pytest.raises(InvalidTransitionError):
        order.transition(OrderStatus.PROCESSING)


def test_order_timestamp_must_be_utc() -> None:
    non_utc = timezone(timedelta(hours=1))

    with pytest.raises(ValidationError, match="UTC"):
        SupplierOrder(
            1,
            2,
            [OrderLine(1, 2, 100)],  # type: ignore[arg-type]
            created_at=datetime(2026, 12, 1, 10, tzinfo=non_utc),
        )


@pytest.mark.parametrize("field_name", ["created_at", "updated_at"])
def test_order_timestamp_must_be_a_datetime(field_name: str) -> None:
    values = {field_name: "not-a-datetime"}

    with pytest.raises(ValidationError, match="must be a datetime"):
        SupplierOrder(
            1,
            2,
            [OrderLine(1, 2, 100)],  # type: ignore[arg-type]
            **values,  # type: ignore[arg-type]
        )


def test_supplier_rejects_invalid_contact_and_active_flag() -> None:
    with pytest.raises(ValidationError, match="contact must be text"):
        Supplier("Supplier", contact=123)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="true or false"):
        Supplier("Supplier", active=1)  # type: ignore[arg-type]


def test_stock_row_rejects_invalid_types() -> None:
    with pytest.raises(ValidationError, match="usable quantity"):
        StockRow(1, True, StockStatus.OUT, None)
    with pytest.raises(ValidationError, match="stock status"):
        StockRow(1, 0, "OUT", None)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="next expiry"):
        StockRow(1, 0, StockStatus.OUT, "2027-01-01")  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="expired batch count"):
        StockRow(1, 0, StockStatus.OUT, None, expired_batch_count=True)
    with pytest.raises(ValidationError, match="medicine name"):
        StockRow(1, 0, StockStatus.OUT, None, medicine_name=123)  # type: ignore[arg-type]

