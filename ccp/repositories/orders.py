"""Supplier-order repository contract and SQLite implementation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import sqlite3
from typing import Protocol

from ccp.db.time import to_utc_text
from ccp.domain import (
    ConflictError,
    NotFoundError,
    OrderLine,
    OrderStatus,
    SupplierOrder,
    Supplier,
    ValidationError,
)


@dataclass(frozen=True, slots=True)
class OrderQuery:
    search: str | None = None
    status: OrderStatus | None = None

    def __post_init__(self) -> None:
        if self.search is not None and not isinstance(self.search, str):
            raise ValidationError("order search must be text")
        if self.status is not None and not isinstance(self.status, OrderStatus):
            raise ValidationError("order status filter is invalid")


@dataclass(frozen=True, slots=True)
class OrderSummary:
    order_id: int
    supplier_id: int
    supplier_name: str
    status: OrderStatus
    created_at: datetime
    total_pence: int


class OrderRepository(Protocol):
    def list_active_suppliers(self) -> list[Supplier]: ...

    def is_supplier_active(self, supplier_id: int) -> bool: ...

    def active_medicine_ids(self, medicine_ids: set[int]) -> set[int]: ...

    def insert(self, order: SupplierOrder, timestamp: datetime) -> int: ...

    def get(self, order_id: int) -> SupplierOrder: ...

    def save_status(
        self, order_id: int, status: OrderStatus, updated_at: datetime
    ) -> None: ...

    def list(self, query: OrderQuery) -> list[OrderSummary]: ...


class SQLiteOrderRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def list_active_suppliers(self) -> list[Supplier]:
        rows = self._connection.execute(
            """
            SELECT id, name, contact, active
            FROM suppliers
            WHERE active = 1
            ORDER BY name COLLATE NOCASE
            """
        ).fetchall()
        return [
            Supplier(
                id=int(row["id"]),
                name=str(row["name"]),
                contact=str(row["contact"]) if row["contact"] is not None else None,
                active=bool(row["active"]),
            )
            for row in rows
        ]

    def is_supplier_active(self, supplier_id: int) -> bool:
        row = self._connection.execute(
            "SELECT active FROM suppliers WHERE id = ?", (supplier_id,)
        ).fetchone()
        return row is not None and bool(row["active"])

    def active_medicine_ids(self, medicine_ids: set[int]) -> set[int]:
        if not medicine_ids:
            return set()
        placeholders = ",".join("?" for _ in medicine_ids)
        rows = self._connection.execute(
            f"SELECT id FROM medicines WHERE active = 1 AND id IN ({placeholders})",
            tuple(sorted(medicine_ids)),
        ).fetchall()
        return {int(row["id"]) for row in rows}

    def insert(self, order: SupplierOrder, timestamp: datetime) -> int:
        timestamp_text = to_utc_text(timestamp)
        try:
            cursor = self._connection.execute(
                """
                INSERT INTO supplier_orders(
                    supplier_id, created_by, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    order.supplier_id,
                    order.created_by,
                    order.status.value,
                    timestamp_text,
                    timestamp_text,
                ),
            )
            order_id = int(cursor.lastrowid)
            self._connection.executemany(
                """
                INSERT INTO order_lines(
                    order_id, medicine_id, quantity, unit_cost_pence
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        order_id,
                        line.medicine_id,
                        line.quantity,
                        line.unit_cost_pence,
                    )
                    for line in order.lines
                ],
            )
        except sqlite3.IntegrityError as error:
            raise ConflictError("supplier order conflicts with existing data") from error
        return order_id

    def get(self, order_id: int) -> SupplierOrder:
        row = self._connection.execute(
            """
            SELECT id, supplier_id, created_by, status, created_at, updated_at
            FROM supplier_orders
            WHERE id = ?
            """,
            (order_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("supplier order was not found")
        line_rows = self._connection.execute(
            """
            SELECT id, order_id, medicine_id, quantity, unit_cost_pence
            FROM order_lines
            WHERE order_id = ?
            ORDER BY id
            """,
            (order_id,),
        ).fetchall()
        lines = tuple(
            OrderLine(
                id=int(line["id"]),
                order_id=int(line["order_id"]),
                medicine_id=int(line["medicine_id"]),
                quantity=int(line["quantity"]),
                unit_cost_pence=int(line["unit_cost_pence"]),
            )
            for line in line_rows
        )
        return SupplierOrder(
            id=int(row["id"]),
            supplier_id=int(row["supplier_id"]),
            created_by=int(row["created_by"]),
            status=OrderStatus(str(row["status"])),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
            lines=lines,
        )

    def save_status(
        self, order_id: int, status: OrderStatus, updated_at: datetime
    ) -> None:
        cursor = self._connection.execute(
            """
            UPDATE supplier_orders
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            (status.value, to_utc_text(updated_at), order_id),
        )
        if cursor.rowcount != 1:
            raise NotFoundError("supplier order was not found")

    def list(self, query: OrderQuery) -> list[OrderSummary]:
        where: list[str] = []
        parameters: list[object] = []
        if query.status is not None:
            where.append("supplier_order.status = ?")
            parameters.append(query.status.value)
        if query.search and query.search.strip():
            where.append(
                "(CAST(supplier_order.id AS TEXT) LIKE ? "
                "OR supplier.name LIKE ? COLLATE NOCASE)"
            )
            search = f"%{query.search.strip()}%"
            parameters.extend([search, search])
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        rows = self._connection.execute(
            f"""
            SELECT
                supplier_order.id AS order_id,
                supplier_order.supplier_id,
                supplier.name AS supplier_name,
                supplier_order.status,
                supplier_order.created_at,
                COALESCE(SUM(line.quantity * line.unit_cost_pence), 0) AS total_pence
            FROM supplier_orders AS supplier_order
            JOIN suppliers AS supplier ON supplier.id = supplier_order.supplier_id
            LEFT JOIN order_lines AS line ON line.order_id = supplier_order.id
            {where_sql}
            GROUP BY supplier_order.id, supplier.name
            ORDER BY supplier_order.created_at DESC, supplier_order.id DESC
            """,
            parameters,
        ).fetchall()
        return [
            OrderSummary(
                order_id=int(row["order_id"]),
                supplier_id=int(row["supplier_id"]),
                supplier_name=str(row["supplier_name"]),
                status=OrderStatus(str(row["status"])),
                created_at=datetime.fromisoformat(str(row["created_at"])),
                total_pence=int(row["total_pence"]),
            )
            for row in rows
        ]

