"""Inventory repository contract and SQLite implementation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import sqlite3
from typing import Protocol

from ccp.domain import (
    ConflictError,
    Medicine,
    NotFoundError,
    StockBatch,
    StockRow,
    StockStatus,
    ValidationError,
)


@dataclass(frozen=True, slots=True)
class InventoryQuery:
    search: str | None = None
    status: StockStatus | None = None
    expiring_only: bool = False

    def __post_init__(self) -> None:
        if self.search is not None and not isinstance(self.search, str):
            raise ValidationError("inventory search must be text")
        if self.status is not None and not isinstance(self.status, StockStatus):
            raise ValidationError("inventory status filter is invalid")
        if not isinstance(self.expiring_only, bool):
            raise ValidationError("expiring-only filter must be true or false")


class InventoryRepository(Protocol):
    def insert_medicine(self, medicine: Medicine) -> int: ...

    def update_medicine(self, medicine_id: int, medicine: Medicine) -> None: ...

    def get_medicine(self, medicine_id: int) -> Medicine: ...

    def archive_medicine(self, medicine_id: int) -> None: ...

    def insert_batch(self, batch: StockBatch) -> int: ...

    def get_batch(self, batch_id: int) -> StockBatch: ...

    def list_batches(self, medicine_id: int) -> list[StockBatch]: ...

    def save_batch(self, batch: StockBatch) -> None: ...

    def insert_stock_movement(
        self,
        batch_id: int,
        actor_id: int,
        delta: int,
        reason: str,
        occurred_at: str,
        order_line_id: int | None = None,
    ) -> int: ...

    def list_stock(
        self,
        query: InventoryQuery,
        today: date,
        expiry_warning_days: int,
    ) -> list[StockRow]: ...


class SQLiteInventoryRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def insert_medicine(self, medicine: Medicine) -> int:
        try:
            cursor = self._connection.execute(
                """
                INSERT INTO medicines(
                    name, dosage, purpose, restricted, reorder_level, active
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    medicine.name,
                    medicine.dosage,
                    medicine.purpose,
                    int(medicine.restricted),
                    medicine.reorder_level,
                    int(medicine.active),
                ),
            )
        except sqlite3.IntegrityError as error:
            raise ConflictError(
                "a medicine with this name and dosage already exists"
            ) from error
        return int(cursor.lastrowid)

    def update_medicine(self, medicine_id: int, medicine: Medicine) -> None:
        try:
            cursor = self._connection.execute(
                """
                UPDATE medicines
                SET name = ?, dosage = ?, purpose = ?, restricted = ?,
                    reorder_level = ?
                WHERE id = ? AND active = 1
                """,
                (
                    medicine.name,
                    medicine.dosage,
                    medicine.purpose,
                    int(medicine.restricted),
                    medicine.reorder_level,
                    medicine_id,
                ),
            )
        except sqlite3.IntegrityError as error:
            raise ConflictError(
                "a medicine with this name and dosage already exists"
            ) from error
        if cursor.rowcount != 1:
            raise NotFoundError("active medicine was not found")

    def get_medicine(self, medicine_id: int) -> Medicine:
        row = self._connection.execute(
            """
            SELECT id, name, dosage, purpose, restricted, reorder_level, active
            FROM medicines
            WHERE id = ?
            """,
            (medicine_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("medicine was not found")
        return Medicine(
            id=int(row["id"]),
            name=str(row["name"]),
            dosage=str(row["dosage"]),
            purpose=str(row["purpose"]),
            restricted=bool(row["restricted"]),
            reorder_level=int(row["reorder_level"]),
            active=bool(row["active"]),
        )

    def archive_medicine(self, medicine_id: int) -> None:
        stock_quantity = self._connection.execute(
            """
            SELECT COALESCE(SUM(quantity), 0)
            FROM stock_batches
            WHERE medicine_id = ?
            """,
            (medicine_id,),
        ).fetchone()[0]
        if int(stock_quantity) > 0:
            raise ValidationError(
                "medicine cannot be archived while physical stock remains"
            )
        open_order = self._connection.execute(
            """
            SELECT 1
            FROM order_lines AS line
            JOIN supplier_orders AS supplier_order
              ON supplier_order.id = line.order_id
            WHERE line.medicine_id = ?
              AND supplier_order.status NOT IN ('RECEIVED', 'CANCELLED')
            LIMIT 1
            """,
            (medicine_id,),
        ).fetchone()
        if open_order is not None:
            raise ValidationError(
                "medicine cannot be archived while an open order references it"
            )
        cursor = self._connection.execute(
            "UPDATE medicines SET active = 0 WHERE id = ? AND active = 1",
            (medicine_id,),
        )
        if cursor.rowcount != 1:
            raise NotFoundError("active medicine was not found")

    def insert_batch(self, batch: StockBatch) -> int:
        try:
            cursor = self._connection.execute(
                """
                INSERT INTO stock_batches(
                    medicine_id, lot, expiry_date, quantity
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    batch.medicine_id,
                    batch.lot,
                    batch.expiry_date.isoformat(),
                    batch.quantity,
                ),
            )
        except sqlite3.IntegrityError as error:
            raise ConflictError(
                "the medicine batch conflicts with an existing record"
            ) from error
        return int(cursor.lastrowid)

    def get_batch(self, batch_id: int) -> StockBatch:
        row = self._connection.execute(
            """
            SELECT id, medicine_id, lot, expiry_date, quantity
            FROM stock_batches
            WHERE id = ?
            """,
            (batch_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("stock batch was not found")
        return StockBatch(
            id=int(row["id"]),
            medicine_id=int(row["medicine_id"]),
            lot=str(row["lot"]),
            expiry_date=date.fromisoformat(str(row["expiry_date"])),
            quantity=int(row["quantity"]),
        )

    def list_batches(self, medicine_id: int) -> list[StockBatch]:
        rows = self._connection.execute(
            """
            SELECT id, medicine_id, lot, expiry_date, quantity
            FROM stock_batches
            WHERE medicine_id = ?
            ORDER BY expiry_date, lot COLLATE NOCASE
            """,
            (medicine_id,),
        ).fetchall()
        return [
            StockBatch(
                id=int(row["id"]),
                medicine_id=int(row["medicine_id"]),
                lot=str(row["lot"]),
                expiry_date=date.fromisoformat(str(row["expiry_date"])),
                quantity=int(row["quantity"]),
            )
            for row in rows
        ]

    def save_batch(self, batch: StockBatch) -> None:
        if batch.id is None:
            raise ValidationError("a persisted batch id is required")
        cursor = self._connection.execute(
            "UPDATE stock_batches SET quantity = ? WHERE id = ?",
            (batch.quantity, batch.id),
        )
        if cursor.rowcount != 1:
            raise NotFoundError("stock batch was not found")

    def insert_stock_movement(
        self,
        batch_id: int,
        actor_id: int,
        delta: int,
        reason: str,
        occurred_at: str,
        order_line_id: int | None = None,
    ) -> int:
        cursor = self._connection.execute(
            """
            INSERT INTO stock_movements(
                batch_id, actor_id, order_line_id, delta, reason, occurred_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (batch_id, actor_id, order_line_id, delta, reason, occurred_at),
        )
        return int(cursor.lastrowid)

    def list_stock(
        self,
        query: InventoryQuery,
        today: date,
        expiry_warning_days: int,
    ) -> list[StockRow]:
        warning_date = today + timedelta(days=expiry_warning_days)
        parameters: list[object] = [
            today.isoformat(),
            today.isoformat(),
            today.isoformat(),
            warning_date.isoformat(),
            today.isoformat(),
        ]
        where = "WHERE medicine.active = 1"
        if query.search and query.search.strip():
            where += " AND (medicine.name LIKE ? COLLATE NOCASE OR medicine.dosage LIKE ? COLLATE NOCASE)"
            search = f"%{query.search.strip()}%"
            parameters.extend([search, search])
        rows = self._connection.execute(
            f"""
            SELECT
                medicine.id AS medicine_id,
                medicine.name AS medicine_name,
                medicine.dosage AS dosage,
                medicine.reorder_level AS reorder_level,
                COALESCE(SUM(
                    CASE WHEN batch.expiry_date >= ? THEN batch.quantity ELSE 0 END
                ), 0) AS usable_quantity,
                MIN(
                    CASE
                        WHEN batch.expiry_date >= ? AND batch.quantity > 0
                        THEN batch.expiry_date
                    END
                ) AS next_expiry,
                COALESCE(SUM(
                    CASE
                        WHEN batch.expiry_date BETWEEN ? AND ?
                             AND batch.quantity > 0
                        THEN 1 ELSE 0
                    END
                ), 0) AS expiring_batch_count
                ,COALESCE(SUM(
                    CASE
                        WHEN batch.expiry_date < ? AND batch.quantity > 0
                        THEN 1 ELSE 0
                    END
                ), 0) AS expired_batch_count
            FROM medicines AS medicine
            LEFT JOIN stock_batches AS batch
              ON batch.medicine_id = medicine.id
            {where}
            GROUP BY medicine.id, medicine.name, medicine.dosage, medicine.reorder_level
            ORDER BY medicine.name COLLATE NOCASE, medicine.dosage COLLATE NOCASE
            """,
            parameters,
        ).fetchall()
        results: list[StockRow] = []
        for row in rows:
            usable = int(row["usable_quantity"])
            reorder_level = int(row["reorder_level"])
            if usable == 0:
                status = StockStatus.OUT
            elif usable <= reorder_level:
                status = StockStatus.LOW
            else:
                status = StockStatus.IN_STOCK
            stock_row = StockRow(
                medicine_id=int(row["medicine_id"]),
                usable_quantity=usable,
                status=status,
                next_expiry=(
                    date.fromisoformat(str(row["next_expiry"]))
                    if row["next_expiry"] is not None
                    else None
                ),
                expiring_batch_count=int(row["expiring_batch_count"]),
                expired_batch_count=int(row["expired_batch_count"]),
                medicine_name=str(row["medicine_name"]),
                dosage=str(row["dosage"]),
            )
            if query.status is not None and stock_row.status is not query.status:
                continue
            if query.expiring_only and stock_row.expiring_batch_count == 0:
                continue
            results.append(stock_row)
        return results

