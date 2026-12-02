"""Authorized inventory operations with atomic persistence and auditing."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
import sqlite3

from ccp.db import UnitOfWork
from ccp.domain import Medicine, Permission, StockBatch, StockRow, ValidationError
from ccp.repositories import InventoryQuery, InventoryRepository
from ccp.security import Authorization, UserContext
from ccp.services.audit import AuditSink, Clock, to_utc_text, utc_now


UnitOfWorkFactory = Callable[[], UnitOfWork]
RepositoryFactory = Callable[[sqlite3.Connection], InventoryRepository]
AuditWriterFactory = Callable[[sqlite3.Connection], AuditSink]
DateProvider = Callable[[], date]


class InventoryService:
    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        repository_factory: RepositoryFactory,
        audit_writer_factory: AuditWriterFactory,
        authorization: Authorization | None = None,
        clock: Clock = utc_now,
        date_provider: DateProvider = date.today,
        expiry_warning_days: int = 30,
    ) -> None:
        if expiry_warning_days < 0:
            raise ValueError("expiry warning days must be zero or greater")
        self._unit_of_work_factory = unit_of_work_factory
        self._authorization = authorization or Authorization()
        self._repository_factory = repository_factory
        self._clock = clock
        self._audit_writer_factory = audit_writer_factory
        self._date_provider = date_provider
        self._expiry_warning_days = expiry_warning_days

    def add_medicine(self, context: UserContext, medicine: Medicine) -> int:
        self._authorization.require(context, Permission.INVENTORY_WRITE)
        if not isinstance(medicine, Medicine):
            raise ValidationError("medicine must be a Medicine")
        medicine.validate()
        if medicine.id is not None:
            raise ValidationError("new medicine must not already have an id")
        if not medicine.active:
            raise ValidationError("new medicine must be active")
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            medicine_id = repository.insert_medicine(medicine)
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "MEDICINE_CREATED",
                "medicine",
                medicine_id,
                {"name": medicine.name, "dosage": medicine.dosage},
            )
            unit_of_work.commit()
        return medicine_id

    def get_medicine(self, context: UserContext, medicine_id: int) -> Medicine:
        self._authorization.require(context, Permission.INVENTORY_READ)
        self._require_identifier(medicine_id, "medicine id")
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            medicine = repository.get_medicine(medicine_id)
            unit_of_work.commit()
        return medicine

    def update_medicine(
        self, context: UserContext, medicine_id: int, medicine: Medicine
    ) -> None:
        self._authorization.require(context, Permission.INVENTORY_WRITE)
        self._require_identifier(medicine_id, "medicine id")
        if not isinstance(medicine, Medicine):
            raise ValidationError("medicine must be a Medicine")
        medicine.validate()
        if medicine.id is not None and medicine.id != medicine_id:
            raise ValidationError("medicine id does not match the update target")
        if not medicine.active:
            raise ValidationError("use archive_medicine to deactivate a medicine")
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            repository.update_medicine(medicine_id, medicine)
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "MEDICINE_UPDATED",
                "medicine",
                medicine_id,
                {"name": medicine.name, "dosage": medicine.dosage},
            )
            unit_of_work.commit()

    def list_batches(
        self, context: UserContext, medicine_id: int
    ) -> list[StockBatch]:
        self._authorization.require(context, Permission.INVENTORY_READ)
        self._require_identifier(medicine_id, "medicine id")
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            repository.get_medicine(medicine_id)
            batches = repository.list_batches(medicine_id)
            unit_of_work.commit()
        return batches

    def archive_medicine(self, context: UserContext, medicine_id: int) -> None:
        self._authorization.require(context, Permission.INVENTORY_WRITE)
        self._require_identifier(medicine_id, "medicine id")
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            repository.archive_medicine(medicine_id)
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "MEDICINE_ARCHIVED",
                "medicine",
                medicine_id,
            )
            unit_of_work.commit()

    def add_batch(
        self,
        context: UserContext,
        batch: StockBatch,
        reason: str = "Initial stock",
    ) -> int:
        self._authorization.require(context, Permission.INVENTORY_WRITE)
        if not isinstance(batch, StockBatch):
            raise ValidationError("batch must be a StockBatch")
        batch.validate()
        if batch.id is not None:
            raise ValidationError("new stock batch must not already have an id")
        reason_text = self._require_reason(reason)
        timestamp = to_utc_text(self._clock())
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            medicine = repository.get_medicine(batch.medicine_id)
            if not medicine.active:
                raise ValidationError("cannot add a batch to an archived medicine")
            batch_id = repository.insert_batch(batch)
            if batch.quantity > 0:
                repository.insert_stock_movement(
                    batch_id,
                    context.user_id,
                    batch.quantity,
                    reason_text,
                    timestamp,
                )
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "BATCH_CREATED",
                "stock_batch",
                batch_id,
                {
                    "medicine_id": batch.medicine_id,
                    "lot": batch.lot,
                    "quantity": batch.quantity,
                },
            )
            unit_of_work.commit()
        return batch_id

    def adjust_stock(
        self,
        context: UserContext,
        batch_id: int,
        delta: int,
        reason: str,
    ) -> None:
        self._authorization.require(context, Permission.INVENTORY_WRITE)
        self._require_identifier(batch_id, "batch id")
        reason_text = self._require_reason(reason)
        timestamp = to_utc_text(self._clock())
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            batch = repository.get_batch(batch_id)
            medicine = repository.get_medicine(batch.medicine_id)
            if not medicine.active:
                raise ValidationError(
                    "cannot adjust stock for an archived medicine"
                )
            batch.adjust(delta)
            repository.save_batch(batch)
            repository.insert_stock_movement(
                batch_id,
                context.user_id,
                delta,
                reason_text,
                timestamp,
            )
            self._audit_writer_factory(unit_of_work.connection).append(
                context,
                "STOCK_ADJUSTED",
                "stock_batch",
                batch_id,
                {
                    "delta": delta,
                    "new_quantity": batch.quantity,
                    "reason": reason_text,
                },
            )
            unit_of_work.commit()

    def list_stock(
        self,
        context: UserContext,
        query: InventoryQuery | None = None,
    ) -> list[StockRow]:
        self._authorization.require(context, Permission.INVENTORY_READ)
        if query is not None and not isinstance(query, InventoryQuery):
            raise ValidationError("inventory query must be an InventoryQuery")
        effective_query = query or InventoryQuery()
        with self._unit_of_work_factory() as unit_of_work:
            repository = self._repository_factory(unit_of_work.connection)
            rows = repository.list_stock(
                effective_query,
                self._date_provider(),
                self._expiry_warning_days,
            )
            unit_of_work.commit()
        return rows

    @staticmethod
    def _require_identifier(value: int, field_name: str) -> None:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValidationError(f"{field_name} must be a positive integer")

    @staticmethod
    def _require_reason(reason: str) -> str:
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError("stock movement reason is required")
        return reason.strip()

