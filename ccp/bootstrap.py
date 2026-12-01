"""Application composition root and database startup."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import partial
from collections.abc import Callable

from ccp.config import AppConfig
from ccp.db import UnitOfWork, apply_migrations, connect_database
from ccp.db.time import Clock, utc_now
from ccp.demo import (
    DevelopmentSessionProvider,
    load_demo_fixtures,
    validate_demo_destination,
)
from ccp.repositories import SQLiteInventoryRepository, SQLiteOrderRepository
from ccp.services import AuditWriter, InventoryService, OrderService


@dataclass(frozen=True, slots=True)
class ApplicationContainer:
    config: AppConfig
    inventory_service: InventoryService
    order_service: OrderService
    development_sessions: DevelopmentSessionProvider | None


def bootstrap_application(
    config: AppConfig | None = None,
    clock: Clock = utc_now,
    date_provider: Callable[[], date] = date.today,
) -> ApplicationContainer:
    """Apply migrations, optionally seed demo data, and wire dependencies."""

    effective_config = config or AppConfig.load()
    if effective_config.demo_mode:
        validate_demo_destination(effective_config)
    setup = connect_database(effective_config.database_path)
    try:
        apply_migrations(setup)
    finally:
        setup.close()
    if effective_config.demo_mode:
        load_demo_fixtures(
            effective_config, clock=clock, date_provider=date_provider
        )

    connection_factory = partial(connect_database, effective_config.database_path)
    unit_of_work_factory = lambda: UnitOfWork(connection_factory)
    audit_writer_factory = lambda connection: AuditWriter(connection, clock=clock)
    inventory_service = InventoryService(
        unit_of_work_factory=unit_of_work_factory,
        repository_factory=SQLiteInventoryRepository,
        audit_writer_factory=audit_writer_factory,
        clock=clock,
        date_provider=date_provider,
        expiry_warning_days=effective_config.expiry_warning_days,
    )
    order_service = OrderService(
        unit_of_work_factory=unit_of_work_factory,
        order_repository_factory=SQLiteOrderRepository,
        inventory_repository_factory=SQLiteInventoryRepository,
        audit_writer_factory=audit_writer_factory,
        clock=clock,
        date_provider=date_provider,
    )
    sessions = (
        DevelopmentSessionProvider(effective_config)
        if effective_config.demo_mode
        else None
    )
    return ApplicationContainer(
        config=effective_config,
        inventory_service=inventory_service,
        order_service=order_service,
        development_sessions=sessions,
    )

