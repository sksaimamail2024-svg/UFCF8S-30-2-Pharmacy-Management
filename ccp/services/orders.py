"""Authorized supplier-order workflows with atomic stock receipt."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
import sqlite3

from ccp.db import UnitOfWork
from ccp.db.time import Clock, to_utc_text, utc_now
from ccp.domain import (
    OrderReceipt,
    OrderStatus,
    Permission,
    StockBatch,
    Supplier,
    SupplierOrder,
    ValidationError,
)
from ccp.repositories import (
    InventoryRepository,
    OrderQuery,
    OrderRepository,
    OrderSummary,
)
from ccp.security import Authorization, UserContext
from ccp.services.audit import AuditSink


UnitOfWorkFactory = Callable[[], UnitOfWork]
OrderRepositoryFactory = Callable[[sqlite3.Connection], OrderRepository]
InventoryRepositoryFactory = Callable[[sqlite3.Connection], InventoryRepository]
AuditWriterFactory = Callable[[sqlite3.Connection], AuditSink]
DateProvider = Callable[[], date]


class OrderService:
    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        order_repository_factory: OrderRepositoryFactory,
        inventory_repository_factory: InventoryRepositoryFactory,
        audit_writer_factory: AuditWriterFactory,
        authorization: Authorization | None = None,
        clock: Clock = utc_now,
        date_provider: DateProvider = date.today,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._order_repository_factory = order_repository_factory
        self._inventory_repository_factory = inventory_repository_factory
        self._audit_writer_factory = audit_writer_factory
        self._authorization = authorization or Authorization()
        self._clock = clock
        self._date_provider = date_provider

    def create_order(self, context: UserContext, order: SupplierOrder) -> int:
        self._authorization.require(context, Permission.ORDER_WRITE)
        if not isinstance(order, SupplierOrder):
            raise ValidationError("order must be a SupplierOrder")
        order.validate()
        self._validate_new_order(context, order)
        timestamp = self._clock()
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._order_repository_factory(unit_of_work.connection)
            if not repository.is_supplier_active(order.supplier_id):
                raise ValidationError("supplier must exist and be active")
            medicine_ids = {line.medicine_id for line in order.lines}
            if repository.active_medicine_ids(medicine_ids) != medicine_ids:
                raise ValidationError("all ordered medicines must exist and be active")
            order_id = repository.insert(order, timestamp)
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "ORDER_CREATED",
                "supplier_order",
                order_id,
                {
                    "supplier_id": order.supplier_id,
                    "line_count": len(order.lines),
                    "total_pence": order.total_pence(),
                    "status": OrderStatus.PLACED.value,
                },
            )
            unit_of_work.commit()
        return order_id

    def get_order(self, context: UserContext, order_id: int) -> SupplierOrder:
        self._authorization.require(context, Permission.ORDER_READ)
        self._require_identifier(order_id, "order id")
        with self._unit_of_work_factory() as unit_of_work:
            order = self._order_repository_factory(unit_of_work.connection).get(
                order_id
            )
            unit_of_work.commit()
        return order

    def list_active_suppliers(self, context: UserContext) -> list[Supplier]:
        self._authorization.require(context, Permission.ORDER_READ)
        with self._unit_of_work_factory() as unit_of_work:
            suppliers = self._order_repository_factory(
                unit_of_work.connection
            ).list_active_suppliers()
            unit_of_work.commit()
        return suppliers

    def list_orders(
        self, context: UserContext, query: OrderQuery | None = None
    ) -> list[OrderSummary]:
        self._authorization.require(context, Permission.ORDER_READ)
        if query is not None and not isinstance(query, OrderQuery):
            raise ValidationError("order query must be an OrderQuery")
        with self._unit_of_work_factory() as unit_of_work:
            rows = self._order_repository_factory(unit_of_work.connection).list(
                query or OrderQuery()
            )
            unit_of_work.commit()
        return rows

    def transition(
        self,
        context: UserContext,
        order_id: int,
        next_status: OrderStatus,
    ) -> None:
        self._authorization.require(context, Permission.ORDER_WRITE)
        self._require_identifier(order_id, "order id")
        if next_status is OrderStatus.RECEIVED:
            raise ValidationError("use receive_order to mark an order as received")
        timestamp = self._clock()
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._order_repository_factory(unit_of_work.connection)
            order = repository.get(order_id)
            previous_status = order.status
            order.transition(next_status)
            repository.save_status(order_id, order.status, timestamp)
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "ORDER_STATUS_CHANGED",
                "supplier_order",
                order_id,
                {
                    "from": previous_status.value,
                    "to": order.status.value,
                },
            )
            unit_of_work.commit()

    def receive_order(
        self,
        context: UserContext,
        order_id: int,
        receipt: OrderReceipt,
    ) -> None:
        self._authorization.require(context, Permission.ORDER_WRITE)
        self._require_identifier(order_id, "order id")
        if not isinstance(receipt, OrderReceipt):
            raise ValidationError("receipt must be an OrderReceipt")
        receipt.validate()
        timestamp = self._clock()
        timestamp_text = to_utc_text(timestamp)
        today = self._date_provider()
        with self._unit_of_work_factory() as unit_of_work:
            order_repository = self._order_repository_factory(
                unit_of_work.connection
            )
            inventory_repository = self._inventory_repository_factory(
                unit_of_work.connection
            )
            order = order_repository.get(order_id)
            if order.status is not OrderStatus.DISPATCHED:
                raise ValidationError("only a dispatched order can be received")
            order_lines = {line.id: line for line in order.lines}
            receipt_lines = {line.order_line_id: line for line in receipt.lines}
            if None in order_lines or set(order_lines) != set(receipt_lines):
                raise ValidationError(
                    "receipt must include every order line exactly once"
                )
            batch_ids: list[int] = []
            for order_line_id, order_line in order_lines.items():
                receipt_line = receipt_lines[order_line_id]
                if receipt_line.quantity != order_line.quantity:
                    raise ValidationError(
                        "receipt quantity must equal the ordered quantity"
                    )
                if receipt_line.expiry_date < today:
                    raise ValidationError(
                        "received stock must not already be expired"
                    )
                batch = StockBatch(
                    medicine_id=order_line.medicine_id,
                    lot=receipt_line.lot,
                    expiry_date=receipt_line.expiry_date,
                    quantity=receipt_line.quantity,
                )
                batch_id = inventory_repository.insert_batch(batch)
                inventory_repository.insert_stock_movement(
                    batch_id,
                    context.user_id,
                    receipt_line.quantity,
                    "Supplier order receipt",
                    timestamp_text,
                    order_line_id=order_line_id,
                )
                batch_ids.append(batch_id)
            order.transition(OrderStatus.RECEIVED)
            order_repository.save_status(order_id, order.status, timestamp)
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "ORDER_RECEIVED",
                "supplier_order",
                order_id,
                {
                    "batch_ids": batch_ids,
                    "line_count": len(batch_ids),
                    "status": OrderStatus.RECEIVED.value,
                },
            )
            unit_of_work.commit()

    @staticmethod
    def _validate_new_order(context: UserContext, order: SupplierOrder) -> None:
        if order.id is not None:
            raise ValidationError("new order must not already have an id")
        if order.created_by != context.user_id:
            raise ValidationError("order creator must match the current user")
        if order.status is not OrderStatus.PLACED:
            raise ValidationError("new order status must be PLACED")
        if order.created_at is not None or order.updated_at is not None:
            raise ValidationError("new order must not contain persisted timestamps")
        if any(line.id is not None or line.order_id is not None for line in order.lines):
            raise ValidationError("new order lines must not contain persisted ids")

    @staticmethod
    def _require_identifier(value: int, field_name: str) -> None:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValidationError(f"{field_name} must be a positive integer")

