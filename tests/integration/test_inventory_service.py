from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

import pytest

from ccp.db import UnitOfWork, apply_migrations, connect_database
from ccp.domain import (
    AuthorizationError,
    ConflictError,
    Medicine,
    Role,
    StockBatch,
    StockStatus,
    ValidationError,
)
from ccp.repositories import InventoryQuery, SQLiteInventoryRepository
from ccp.security import UserContext
from ccp.services import AuditWriter, InventoryService


TODAY = date(2027, 1, 10)
NOW = datetime(2027, 1, 10, 9, 30, tzinfo=timezone.utc)


@pytest.fixture
def inventory_environment(
    tmp_path: Path,
) -> tuple[Path, InventoryService, UserContext, UserContext]:
    path = tmp_path / "inventory.db"
    setup = connect_database(path)
    apply_migrations(setup)
    stock_manager_id = setup.execute(
        "INSERT INTO users(username, role) VALUES ('stock.manager', 'STOCK_MANAGER') RETURNING id"
    ).fetchone()[0]
    counter_id = setup.execute(
        """
        INSERT INTO users(username, role)
        VALUES ('counter.assistant', 'MEDICINE_COUNTER_ASSISTANT')
        RETURNING id
        """
    ).fetchone()[0]
    setup.commit()
    setup.close()

    connection_factory = lambda: connect_database(path)
    service = InventoryService(
        unit_of_work_factory=lambda: UnitOfWork(connection_factory),
        repository_factory=SQLiteInventoryRepository,
        audit_writer_factory=lambda connection: AuditWriter(
            connection, clock=lambda: NOW
        ),
        clock=lambda: NOW,
        date_provider=lambda: TODAY,
    )
    return (
        path,
        service,
        UserContext(stock_manager_id, Role.STOCK_MANAGER),
        UserContext(counter_id, Role.MEDICINE_COUNTER_ASSISTANT),
    )


def _read(path: Path, sql: str, parameters: tuple[object, ...] = ()):
    connection = connect_database(path)
    rows = connection.execute(sql, parameters).fetchall()
    connection.close()
    return rows


def _medicine(name: str = "Aspirin", reorder_level: int = 10) -> Medicine:
    return Medicine(name, "75 mg", "Pain relief", reorder_level)


def test_add_medicine_persists_matching_audit_event(
    inventory_environment,
) -> None:
    path, service, stock_manager, _ = inventory_environment

    medicine_id = service.add_medicine(stock_manager, _medicine())

    medicine = _read(
        path,
        "SELECT name, dosage, reorder_level FROM medicines WHERE id = ?",
        (medicine_id,),
    )[0]
    audit = _read(
        path,
        "SELECT actor_id, action, target_id, occurred_at, detail FROM audit_log",
    )[0]
    assert tuple(medicine) == ("Aspirin", "75 mg", 10)
    assert audit[0] == stock_manager.user_id
    assert audit[1:4] == (
        "MEDICINE_CREATED",
        medicine_id,
        "2027-01-10T09:30:00+00:00",
    )
    assert json.loads(audit[4]) == {"dosage": "75 mg", "name": "Aspirin"}


def test_unauthorized_write_changes_nothing(inventory_environment) -> None:
    path, service, _, counter = inventory_environment

    with pytest.raises(AuthorizationError):
        service.add_medicine(counter, _medicine())

    assert _read(path, "SELECT COUNT(*) FROM medicines")[0][0] == 0
    assert _read(path, "SELECT COUNT(*) FROM audit_log")[0][0] == 0


def test_inventory_service_rejects_malformed_direct_inputs(
    inventory_environment,
) -> None:
    path, service, stock_manager, counter = inventory_environment

    with pytest.raises(ValidationError, match="must be a Medicine"):
        service.add_medicine(stock_manager, None)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="InventoryQuery"):
        service.list_stock(counter, "bad query")  # type: ignore[arg-type]

    assert _read(path, "SELECT COUNT(*) FROM medicines")[0][0] == 0
    assert _read(path, "SELECT COUNT(*) FROM audit_log")[0][0] == 0


@pytest.mark.parametrize(
    "invalid_medicine",
    [
        Medicine("Existing", "10 mg", "Demo", 5, id=99),
        Medicine("Archived", "10 mg", "Demo", 5, active=False),
    ],
)
def test_add_medicine_rejects_non_draft_state(
    inventory_environment, invalid_medicine: Medicine
) -> None:
    path, service, stock_manager, _ = inventory_environment

    with pytest.raises(ValidationError):
        service.add_medicine(stock_manager, invalid_medicine)

    assert _read(path, "SELECT COUNT(*) FROM medicines")[0][0] == 0
    assert _read(path, "SELECT COUNT(*) FROM audit_log")[0][0] == 0


def test_duplicate_medicine_rolls_back_without_extra_audit(
    inventory_environment,
) -> None:
    path, service, stock_manager, _ = inventory_environment
    service.add_medicine(stock_manager, _medicine())

    with pytest.raises(ConflictError):
        service.add_medicine(stock_manager, Medicine("aspirin", "75 MG", "Other", 5))

    assert _read(path, "SELECT COUNT(*) FROM medicines")[0][0] == 1
    assert _read(path, "SELECT COUNT(*) FROM audit_log")[0][0] == 1


def test_update_and_read_medicine(inventory_environment) -> None:
    path, service, stock_manager, counter = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())

    service.update_medicine(
        stock_manager,
        medicine_id,
        Medicine("Aspirin", "75 mg", "Updated purpose", 4, restricted=True),
    )
    loaded = service.get_medicine(counter, medicine_id)

    assert loaded.purpose == "Updated purpose"
    assert loaded.restricted is True
    assert loaded.reorder_level == 4
    assert _read(
        path,
        "SELECT COUNT(*) FROM audit_log WHERE action = 'MEDICINE_UPDATED'",
    )[0][0] == 1


def test_update_rejects_mismatched_entity_id(inventory_environment) -> None:
    path, service, stock_manager, _ = inventory_environment
    first_id = service.add_medicine(stock_manager, _medicine("First"))
    second_id = service.add_medicine(stock_manager, _medicine("Second"))
    mismatched = Medicine("Wrong", "75 mg", "Wrong target", 2, id=first_id)

    with pytest.raises(ValidationError, match="does not match"):
        service.update_medicine(stock_manager, second_id, mismatched)

    row = _read(
        path, "SELECT name, purpose FROM medicines WHERE id = ?", (second_id,)
    )[0]
    assert tuple(row) == ("Second", "Pain relief")


def test_update_rejects_inactive_entity(inventory_environment) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())

    with pytest.raises(ValidationError, match="archive_medicine"):
        service.update_medicine(
            stock_manager,
            medicine_id,
            Medicine("Aspirin", "75 mg", "Pain relief", 10, active=False),
        )

    assert _read(path, "SELECT active FROM medicines WHERE id = ?", (medicine_id,))[0][0] == 1


def test_add_batch_creates_movement_and_audit(inventory_environment) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())

    batch_id = service.add_batch(
        stock_manager,
        StockBatch(medicine_id, "LOT-001", TODAY + timedelta(days=90), 12),
        "Opening balance",
    )

    movement = _read(
        path,
        "SELECT batch_id, actor_id, delta, reason, occurred_at FROM stock_movements",
    )[0]
    assert tuple(movement) == (
        batch_id,
        stock_manager.user_id,
        12,
        "Opening balance",
        "2027-01-10T09:30:00+00:00",
    )
    assert _read(
        path,
        "SELECT COUNT(*) FROM audit_log WHERE action = 'BATCH_CREATED'",
    )[0][0] == 1


def test_list_batches_is_ordered_by_expiry(inventory_environment) -> None:
    _, service, stock_manager, counter = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())
    later_id = service.add_batch(
        stock_manager,
        StockBatch(medicine_id, "LATER", TODAY + timedelta(days=60), 3),
    )
    sooner_id = service.add_batch(
        stock_manager,
        StockBatch(medicine_id, "SOONER", TODAY + timedelta(days=10), 2),
    )

    batches = service.list_batches(counter, medicine_id)

    assert [batch.id for batch in batches] == [sooner_id, later_id]


def test_add_batch_rejects_persisted_entity(inventory_environment) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())

    with pytest.raises(ValidationError, match="must not already have an id"):
        service.add_batch(
            stock_manager,
            StockBatch(
                medicine_id,
                "LOT-EXISTING",
                TODAY + timedelta(days=90),
                2,
                id=77,
            ),
        )

    assert _read(path, "SELECT COUNT(*) FROM stock_batches")[0][0] == 0


def test_failed_negative_adjustment_rolls_back_everything(
    inventory_environment,
) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())
    batch_id = service.add_batch(
        stock_manager,
        StockBatch(medicine_id, "LOT-001", TODAY + timedelta(days=90), 4),
    )
    movement_count = _read(path, "SELECT COUNT(*) FROM stock_movements")[0][0]
    audit_count = _read(path, "SELECT COUNT(*) FROM audit_log")[0][0]

    with pytest.raises(ValidationError, match="negative"):
        service.adjust_stock(stock_manager, batch_id, -5, "Correction")

    assert _read(
        path, "SELECT quantity FROM stock_batches WHERE id = ?", (batch_id,)
    )[0][0] == 4
    assert _read(path, "SELECT COUNT(*) FROM stock_movements")[0][0] == movement_count
    assert _read(path, "SELECT COUNT(*) FROM audit_log")[0][0] == audit_count


def test_valid_adjustment_updates_batch_movement_and_audit(
    inventory_environment,
) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())
    batch_id = service.add_batch(
        stock_manager,
        StockBatch(medicine_id, "LOT-001", TODAY + timedelta(days=90), 4),
    )

    service.adjust_stock(stock_manager, batch_id, 3, "Count correction")

    assert _read(
        path, "SELECT quantity FROM stock_batches WHERE id = ?", (batch_id,)
    )[0][0] == 7
    movement = _read(
        path,
        "SELECT delta, reason FROM stock_movements ORDER BY id DESC LIMIT 1",
    )[0]
    assert tuple(movement) == (3, "Count correction")
    assert _read(
        path,
        "SELECT COUNT(*) FROM audit_log WHERE action = 'STOCK_ADJUSTED'",
    )[0][0] == 1


def test_adjustment_rejects_archived_medicine_without_side_effects(
    inventory_environment,
) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())
    batch_id = service.add_batch(
        stock_manager,
        StockBatch(medicine_id, "EMPTY-LOT", TODAY + timedelta(days=90), 0),
    )
    service.archive_medicine(stock_manager, medicine_id)
    movement_count = _read(path, "SELECT COUNT(*) FROM stock_movements")[0][0]
    audit_count = _read(path, "SELECT COUNT(*) FROM audit_log")[0][0]

    with pytest.raises(ValidationError, match="archived medicine"):
        service.adjust_stock(
            stock_manager, batch_id, 5, "Invalid archived stock addition"
        )

    assert _read(
        path, "SELECT quantity FROM stock_batches WHERE id = ?", (batch_id,)
    )[0][0] == 0
    assert _read(path, "SELECT COUNT(*) FROM stock_movements")[0][0] == movement_count
    assert _read(path, "SELECT COUNT(*) FROM audit_log")[0][0] == audit_count
    assert _read(
        path,
        "SELECT COUNT(*) FROM audit_log WHERE action = 'STOCK_ADJUSTED'",
    )[0][0] == 0


def test_stock_status_and_expiry_boundaries(inventory_environment) -> None:
    _, service, stock_manager, counter = inventory_environment
    out_id = service.add_medicine(stock_manager, _medicine("Out", 10))
    low_id = service.add_medicine(stock_manager, _medicine("Low", 10))
    in_id = service.add_medicine(stock_manager, _medicine("In", 10))
    expired_id = service.add_medicine(stock_manager, _medicine("Expired", 10))
    day_30_id = service.add_medicine(stock_manager, _medicine("Day 30", 1))
    day_31_id = service.add_medicine(stock_manager, _medicine("Day 31", 1))
    service.add_batch(stock_manager, StockBatch(low_id, "L", TODAY, 10))
    service.add_batch(stock_manager, StockBatch(in_id, "I", TODAY + timedelta(days=90), 11))
    service.add_batch(stock_manager, StockBatch(expired_id, "E", TODAY - timedelta(days=1), 100))
    service.add_batch(stock_manager, StockBatch(day_30_id, "D30", TODAY + timedelta(days=30), 2))
    service.add_batch(stock_manager, StockBatch(day_31_id, "D31", TODAY + timedelta(days=31), 2))

    rows = {row.medicine_id: row for row in service.list_stock(counter)}

    assert rows[out_id].status is StockStatus.OUT
    assert rows[low_id].status is StockStatus.LOW
    assert rows[low_id].usable_quantity == 10
    assert rows[low_id].next_expiry == TODAY
    assert rows[low_id].medicine_name == "Low"
    assert rows[low_id].dosage == "75 mg"
    assert rows[in_id].status is StockStatus.IN_STOCK
    assert rows[expired_id].status is StockStatus.OUT
    assert rows[expired_id].usable_quantity == 0
    assert rows[expired_id].expired_batch_count == 1
    assert rows[out_id].expired_batch_count == 0
    assert rows[day_30_id].expiring_batch_count == 1
    assert rows[day_31_id].expiring_batch_count == 0


def test_stock_search_status_and_expiry_filters(inventory_environment) -> None:
    _, service, stock_manager, counter = inventory_environment
    alpha_id = service.add_medicine(stock_manager, _medicine("Alpha", 5))
    beta_id = service.add_medicine(stock_manager, _medicine("Beta", 5))
    service.add_batch(stock_manager, StockBatch(alpha_id, "A", TODAY + timedelta(days=10), 2))
    service.add_batch(stock_manager, StockBatch(beta_id, "B", TODAY + timedelta(days=60), 8))

    search_rows = service.list_stock(counter, InventoryQuery(search="alp"))
    low_rows = service.list_stock(counter, InventoryQuery(status=StockStatus.LOW))
    expiry_rows = service.list_stock(counter, InventoryQuery(expiring_only=True))

    assert [row.medicine_id for row in search_rows] == [alpha_id]
    assert [row.medicine_id for row in low_rows] == [alpha_id]
    assert [row.medicine_id for row in expiry_rows] == [alpha_id]


def test_archive_rejects_physical_stock(inventory_environment) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())
    service.add_batch(
        stock_manager,
        StockBatch(medicine_id, "LOT", TODAY + timedelta(days=10), 1),
    )

    with pytest.raises(ValidationError, match="physical stock"):
        service.archive_medicine(stock_manager, medicine_id)

    assert _read(path, "SELECT active FROM medicines WHERE id = ?", (medicine_id,))[0][0] == 1


def test_archive_rejects_open_order_reference(inventory_environment) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())
    connection = connect_database(path)
    supplier_id = connection.execute(
        "INSERT INTO suppliers(name) VALUES ('Supplier') RETURNING id"
    ).fetchone()[0]
    order_id = connection.execute(
        """
        INSERT INTO supplier_orders(
            supplier_id, created_by, status, created_at, updated_at
        ) VALUES (?, ?, 'PLACED', ?, ?) RETURNING id
        """,
        (
            supplier_id,
            stock_manager.user_id,
            "2027-01-10T09:30:00+00:00",
            "2027-01-10T09:30:00+00:00",
        ),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO order_lines(order_id, medicine_id, quantity, unit_cost_pence)
        VALUES (?, ?, 2, 100)
        """,
        (order_id, medicine_id),
    )
    connection.commit()
    connection.close()

    with pytest.raises(ValidationError, match="open order"):
        service.archive_medicine(stock_manager, medicine_id)


def test_archive_empty_medicine_succeeds(inventory_environment) -> None:
    path, service, stock_manager, _ = inventory_environment
    medicine_id = service.add_medicine(stock_manager, _medicine())

    service.archive_medicine(stock_manager, medicine_id)

    assert _read(path, "SELECT active FROM medicines WHERE id = ?", (medicine_id,))[0][0] == 0
    assert _read(
        path,
        "SELECT COUNT(*) FROM audit_log WHERE action = 'MEDICINE_ARCHIVED'",
    )[0][0] == 1


def test_audit_failure_rolls_back_business_write(
    inventory_environment,
) -> None:
    path, _, stock_manager, _ = inventory_environment
    connection_factory = lambda: connect_database(path)

    class FailingAuditWriter:
        def append(self, *args, **kwargs) -> None:
            raise RuntimeError("forced audit failure")

    service = InventoryService(
        unit_of_work_factory=lambda: UnitOfWork(connection_factory),
        repository_factory=SQLiteInventoryRepository,
        audit_writer_factory=lambda connection: FailingAuditWriter(),  # type: ignore[arg-type]
        clock=lambda: NOW,
        date_provider=lambda: TODAY,
    )

    with pytest.raises(RuntimeError, match="audit failure"):
        service.add_medicine(stock_manager, _medicine())

    assert _read(path, "SELECT COUNT(*) FROM medicines")[0][0] == 0
    assert _read(path, "SELECT COUNT(*) FROM audit_log")[0][0] == 0


