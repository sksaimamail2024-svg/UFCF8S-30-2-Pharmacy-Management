"""Validated entities for inventory and supplier ordering."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ccp.domain.enums import OrderStatus, StockStatus
from ccp.domain.errors import InvalidTransitionError, ValidationError


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text")
    normalized = value.strip()
    if not normalized:
        raise ValidationError(f"{field_name} is required")
    return normalized


def _positive_identifier(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{field_name} must be a positive integer")
    return value


def _boolean(value: bool, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ValidationError(f"{field_name} must be true or false")
    return value


@dataclass(frozen=True, slots=True)
class Medicine:
    name: str
    dosage: str
    purpose: str
    reorder_level: int
    restricted: bool = False
    active: bool = True
    id: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        object.__setattr__(self, "name", _required_text(self.name, "medicine name"))
        object.__setattr__(self, "dosage", _required_text(self.dosage, "dosage"))
        object.__setattr__(self, "purpose", _required_text(self.purpose, "purpose"))
        if isinstance(self.reorder_level, bool) or not isinstance(
            self.reorder_level, int
        ):
            raise ValidationError("reorder level must be an integer")
        if self.reorder_level < 0:
            raise ValidationError("reorder level must be zero or greater")
        _boolean(self.restricted, "restricted")
        _boolean(self.active, "active")
        if self.id is not None:
            _positive_identifier(self.id, "medicine id")


@dataclass(frozen=True, slots=True)
class StockBatch:
    medicine_id: int
    lot: str
    expiry_date: date
    quantity: int
    id: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        _positive_identifier(self.medicine_id, "medicine id")
        object.__setattr__(self, "lot", _required_text(self.lot, "lot"))
        if type(self.expiry_date) is not date:
            raise ValidationError("expiry date must be a date")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise ValidationError("quantity must be an integer")
        if self.quantity < 0:
            raise ValidationError("quantity cannot be negative")
        if self.id is not None:
            _positive_identifier(self.id, "batch id")

    def is_usable(self, today: date) -> bool:
        return self.quantity > 0 and self.expiry_date >= today

    def adjust(self, delta: int) -> None:
        if isinstance(delta, bool) or not isinstance(delta, int):
            raise ValidationError("stock adjustment must be an integer")
        if delta == 0:
            raise ValidationError("stock adjustment cannot be zero")
        updated_quantity = self.quantity + delta
        if updated_quantity < 0:
            raise ValidationError("stock adjustment cannot make quantity negative")
        object.__setattr__(self, "quantity", updated_quantity)


@dataclass(frozen=True, slots=True)
class Supplier:
    name: str
    contact: str | None = None
    active: bool = True
    id: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        object.__setattr__(self, "name", _required_text(self.name, "supplier name"))
        if self.contact is not None:
            if not isinstance(self.contact, str):
                raise ValidationError("supplier contact must be text")
            object.__setattr__(self, "contact", self.contact.strip() or None)
        _boolean(self.active, "active")
        if self.id is not None:
            _positive_identifier(self.id, "supplier id")


@dataclass(frozen=True, slots=True)
class OrderLine:
    medicine_id: int
    quantity: int
    unit_cost_pence: int
    id: int | None = None
    order_id: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        _positive_identifier(self.medicine_id, "medicine id")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise ValidationError("order quantity must be an integer")
        if self.quantity <= 0:
            raise ValidationError("order quantity must be greater than zero")
        if isinstance(self.unit_cost_pence, bool) or not isinstance(
            self.unit_cost_pence, int
        ):
            raise ValidationError("unit cost must be an integer number of pence")
        if self.unit_cost_pence < 0:
            raise ValidationError("unit cost cannot be negative")
        if self.id is not None:
            _positive_identifier(self.id, "order line id")
        if self.order_id is not None:
            _positive_identifier(self.order_id, "order id")

    def subtotal_pence(self) -> int:
        return self.quantity * self.unit_cost_pence


_ALLOWED_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PLACED: frozenset(
        {OrderStatus.PROCESSING, OrderStatus.CANCELLED}
    ),
    OrderStatus.PROCESSING: frozenset(
        {OrderStatus.DISPATCHED, OrderStatus.CANCELLED}
    ),
    OrderStatus.DISPATCHED: frozenset({OrderStatus.RECEIVED}),
    OrderStatus.RECEIVED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}


@dataclass(frozen=True, slots=True)
class SupplierOrder:
    supplier_id: int
    created_by: int
    lines: tuple[OrderLine, ...]
    status: OrderStatus = OrderStatus.PLACED
    created_at: datetime | None = None
    updated_at: datetime | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.lines, (list, tuple)):
            raise ValidationError("order lines must be a list or tuple")
        if not all(isinstance(line, OrderLine) for line in self.lines):
            raise ValidationError("every order line must be an OrderLine")
        object.__setattr__(self, "lines", tuple(self.lines))
        self.validate()

    def validate(self) -> None:
        _positive_identifier(self.supplier_id, "supplier id")
        _positive_identifier(self.created_by, "creator id")
        if not self.lines:
            raise ValidationError("an order must contain at least one line")
        medicine_ids: set[int] = set()
        for line in self.lines:
            line.validate()
            if line.medicine_id in medicine_ids:
                raise ValidationError("an order cannot repeat the same medicine")
            medicine_ids.add(line.medicine_id)
        if not isinstance(self.status, OrderStatus):
            raise ValidationError("invalid order status")
        for timestamp, field_name in (
            (self.created_at, "created timestamp"),
            (self.updated_at, "updated timestamp"),
        ):
            if timestamp is not None:
                if not isinstance(timestamp, datetime):
                    raise ValidationError(f"{field_name} must be a datetime")
                if (
                    timestamp.tzinfo is None
                    or timestamp.utcoffset() != timedelta(0)
                ):
                    raise ValidationError(f"{field_name} must be in UTC")
        if self.id is not None:
            _positive_identifier(self.id, "order id")

    def transition(self, next_status: OrderStatus) -> None:
        if not isinstance(next_status, OrderStatus):
            raise InvalidTransitionError("invalid target order status")
        if next_status not in _ALLOWED_TRANSITIONS[self.status]:
            raise InvalidTransitionError(
                f"order cannot change from {self.status} to {next_status}"
            )
        object.__setattr__(self, "status", next_status)

    def total_pence(self) -> int:
        return sum(line.subtotal_pence() for line in self.lines)


@dataclass(frozen=True, slots=True)
class ReceiptLine:
    order_line_id: int
    lot: str
    expiry_date: date
    quantity: int

    def __post_init__(self) -> None:
        _positive_identifier(self.order_line_id, "order line id")
        object.__setattr__(self, "lot", _required_text(self.lot, "lot"))
        if type(self.expiry_date) is not date:
            raise ValidationError("receipt expiry date must be a date")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise ValidationError("receipt quantity must be an integer")
        if self.quantity <= 0:
            raise ValidationError("receipt quantity must be greater than zero")


@dataclass(frozen=True, slots=True)
class OrderReceipt:
    lines: tuple[ReceiptLine, ...]

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if not isinstance(self.lines, (list, tuple)):
            raise ValidationError("receipt lines must be a list or tuple")
        if not all(isinstance(line, ReceiptLine) for line in self.lines):
            raise ValidationError("every receipt line must be a ReceiptLine")
        object.__setattr__(self, "lines", tuple(self.lines))
        if not self.lines:
            raise ValidationError("a receipt must contain at least one line")
        line_ids = [line.order_line_id for line in self.lines]
        if len(line_ids) != len(set(line_ids)):
            raise ValidationError("a receipt cannot repeat an order line")


@dataclass(frozen=True, slots=True)
class StockRow:
    medicine_id: int
    usable_quantity: int
    status: StockStatus
    next_expiry: date | None
    expiring_batch_count: int = 0
    expired_batch_count: int = 0
    medicine_name: str = ""
    dosage: str = ""

    def __post_init__(self) -> None:
        _positive_identifier(self.medicine_id, "medicine id")
        if isinstance(self.usable_quantity, bool) or not isinstance(
            self.usable_quantity, int
        ):
            raise ValidationError("usable quantity must be an integer")
        if self.usable_quantity < 0:
            raise ValidationError("usable quantity cannot be negative")
        if not isinstance(self.status, StockStatus):
            raise ValidationError("stock status is invalid")
        if self.next_expiry is not None and type(self.next_expiry) is not date:
            raise ValidationError("next expiry must be a date")
        if isinstance(self.expiring_batch_count, bool) or not isinstance(
            self.expiring_batch_count, int
        ):
            raise ValidationError("expiring batch count must be an integer")
        if self.expiring_batch_count < 0:
            raise ValidationError("expiring batch count cannot be negative")
        if isinstance(self.expired_batch_count, bool) or not isinstance(
            self.expired_batch_count, int
        ):
            raise ValidationError("expired batch count must be an integer")
        if self.expired_batch_count < 0:
            raise ValidationError("expired batch count cannot be negative")
        if not isinstance(self.medicine_name, str):
            raise ValidationError("stock row medicine name must be text")
        if not isinstance(self.dosage, str):
            raise ValidationError("stock row dosage must be text")

