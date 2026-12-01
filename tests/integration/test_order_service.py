from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from ccp.db import UnitOfWork, apply_migrations, connect_database
from ccp.domain import (
    AuthorizationError,
    ConflictError,
    InvalidTransitionError,
    OrderLine,
    OrderReceipt,
    OrderStatus,
    ReceiptLine,
    Role,
    SupplierOrder,
    ValidationError,
)
from ccp.repositories import (
    OrderQuery,
    SQLiteInventoryRepository,
    SQLiteOrderRepository,
)
from ccp.security import UserContext
from ccp.services import AuditWriter, OrderService


TODAY = date(2027, 2, 1)
NOW = datetime(2027, 2, 1, 11, 15, tzinfo=timezone.utc)


@pytest.fixture
def order_environment(tmp_path: Path):
    path = tmp_path / "orders.db"
    setup = connect_database(path)
    apply_migrations(setup)
    stock_manager_id = setup.execute(
        "INSERT INTO users(username, role) VALUES ('stock.manager', 'STOCK_MANAGER') RETURNING id"
    ).fetchone()[0]
    finance_id = setup.execute(
        "INSERT INTO users(username, role) VALUES ('finance.manager', 'FINANCE_MANAGER') RETURNING id"
    ).fetchone()[0]
    counter_id = setup.execute(
        "INSERT INTO users(username, role) VALUES ('counter', 'MEDICINE_COUNTER_ASSISTANT') RETURNING id"
    ).fetchone()[0]
    supplier_id = setup.execute(
        "INSERT INTO suppliers(name) VALUES ('Community Supplier') RETURNING id"
    ).fetchone()[0]
    inactive_supplier_id = setup.execute(
        "INSERT INTO suppliers(name, active) VALUES ('Inactive Supplier', 0) RETURNING id"
    ).fetchone()[0]
    medicine_ids = []
    for name in ("Medicine A", "Medicine B"):
        medicine_ids.append(
            setup.execute(
                """
                INSERT INTO medicines(name, dosage, purpose, restricted, reorder_level)
                VALUES (?, '10 mg', 'Demo', 0, 5) RETURNING id
                """,
                (name,),
            ).fetchone()[0]
        )
    inactive_medicine_id = setup.execute(
        """
        INSERT INTO medicines(
            name, dosage, purpose, restricted, reorder_level, active
        ) VALUES ('Inactive Medicine', '5 mg', 'Demo', 0, 5, 0) RETURNING id
        """
    ).fetchone()[0]
    setup.commit()
    setup.close()

    connection_factory = lambda: connect_database(path)
    service = OrderService(
        unit_of_work_factory=lambda: UnitOfWork(connection_factory),
        order_repository_factory=SQLiteOrderRepository,
        inventory_repository_factory=SQLiteInventoryRepository,
        audit_writer_factory=lambda connection: AuditWriter(
            connection, clock=lambda: NOW
        ),
        clock=lambda: NOW,
        date_provider=lambda: TODAY,
    )
    return {
        "path": path,
        "service": service,
        "stock_manager": UserContext(stock_manager_id, Role.STOCK_MANAGER),
        "finance": UserContext(finance_id, Role.FINANCE_MANAGER),
        "counter": UserContext(counter_id, Role.MEDICINE_COUNTER_ASSISTANT),
        "supplier_id": supplier_id,
        "inactive_supplier_id": inactive_supplier_id,
        "medicine_ids": medicine_ids,
        "inactive_medicine_id": inactive_medicine_id,
    }


def _read(path: Path, sql: str, parameters: tuple[object, ...] = ()):
    connection = connect_database(path)
    rows = connection.execute(sql, parameters).fetchall()
    connection.close()
    return rows


def _draft(environment, *, two_lines: bool = False) -> SupplierOrder:
    lines = [OrderLine(environment["medicine_ids"][0], 12, 150)]
    if two_lines:
        lines.append(OrderLine(environment["medicine_ids"][1], 10, 270))
    return SupplierOrder(
        supplier_id=environment["supplier_id"],
        created_by=environment["stock_manager"].user_id,
        lines=lines,  # type: ignore[arg-type]
    )


def _dispatch(environment, order_id: int) -> None:
    service = environment["service"]
    context = environment["stock_manager"]
    service.transition(context, order_id, OrderStatus.PROCESSING)
    service.transition(context, order_id, OrderStatus.DISPATCHED)


def _receipt_for(order: SupplierOrder, *, expiry: date | None = None) -> OrderReceipt:
    return OrderReceipt(
        [
            ReceiptLine(
                line.id,
                f"LOT-{line.id}",
                expiry or TODAY + timedelta(days=90),
                line.quantity,
            )
            for line in order.lines
        ]  # type: ignore[arg-type]
    )


def test_create_order_persists_lines_audit_and_no_stock(order_environment) -> None:
    environment = order_environment
    service = environment["service"]

    order_id = service.create_order(
        environment["stock_manager"], _draft(environment, two_lines=True)
    )

    order = service.get_order(environment["finance"], order_id)
    assert order.status is OrderStatus.PLACED
    assert order.total_pence() == 4500
    assert len(order.lines) == 2
    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 0
    audit = _read(
        environment["path"],
        "SELECT action, target_id, detail FROM audit_log WHERE action = 'ORDER_CREATED'",
    )[0]
    assert audit[0:2] == ("ORDER_CREATED", order_id)
    assert json.loads(audit[2])["total_pence"] == 4500


def test_unauthorized_order_write_changes_nothing(order_environment) -> None:
    environment = order_environment

    with pytest.raises(AuthorizationError):
        environment["service"].create_order(
            environment["counter"], _draft(environment)
        )

    assert _read(environment["path"], "SELECT COUNT(*) FROM supplier_orders")[0][0] == 0


def test_create_rejects_malformed_direct_input(order_environment) -> None:
    environment = order_environment

    with pytest.raises(ValidationError, match="SupplierOrder"):
        environment["service"].create_order(
            environment["stock_manager"], None  # type: ignore[arg-type]
        )

    assert _read(environment["path"], "SELECT COUNT(*) FROM supplier_orders")[0][0] == 0
    assert _read(environment["path"], "SELECT COUNT(*) FROM audit_log")[0][0] == 0


def test_list_rejects_malformed_query(order_environment) -> None:
    environment = order_environment

    with pytest.raises(ValidationError, match="OrderQuery"):
        environment["service"].list_orders(
            environment["finance"], "bad query"  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("reference", ["supplier", "medicine"])
def test_create_order_requires_active_references(
    order_environment, reference: str
) -> None:
    environment = order_environment
    draft = _draft(environment)
    if reference == "supplier":
        draft = SupplierOrder(
            environment["inactive_supplier_id"],
            environment["stock_manager"].user_id,
            draft.lines,
        )
    else:
        draft = SupplierOrder(
            environment["supplier_id"],
            environment["stock_manager"].user_id,
            [OrderLine(environment["inactive_medicine_id"], 2, 100)],  # type: ignore[arg-type]
        )

    with pytest.raises(ValidationError, match="active"):
        environment["service"].create_order(environment["stock_manager"], draft)

    assert _read(environment["path"], "SELECT COUNT(*) FROM supplier_orders")[0][0] == 0


def test_create_order_rejects_persisted_or_wrong_creator(order_environment) -> None:
    environment = order_environment
    base = _draft(environment)
    persisted = SupplierOrder(
        base.supplier_id,
        base.created_by,
        base.lines,
        id=99,
    )
    wrong_creator = SupplierOrder(
        base.supplier_id,
        environment["finance"].user_id,
        base.lines,
    )

    with pytest.raises(ValidationError, match="already have an id"):
        environment["service"].create_order(
            environment["stock_manager"], persisted
        )
    with pytest.raises(ValidationError, match="current user"):
        environment["service"].create_order(
            environment["stock_manager"], wrong_creator
        )


def test_list_orders_supports_supplier_and_status_filters(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    first_id = service.create_order(context, _draft(environment))
    second_id = service.create_order(context, _draft(environment, two_lines=True))
    service.transition(context, second_id, OrderStatus.PROCESSING)

    by_supplier = service.list_orders(
        environment["finance"], OrderQuery(search="community")
    )
    processing = service.list_orders(
        environment["finance"], OrderQuery(status=OrderStatus.PROCESSING)
    )

    assert {row.order_id for row in by_supplier} == {first_id, second_id}
    assert [row.order_id for row in processing] == [second_id]
    assert processing[0].total_pence == 4500


def test_list_active_suppliers_excludes_inactive_records(order_environment) -> None:
    environment = order_environment

    suppliers = environment["service"].list_active_suppliers(
        environment["finance"]
    )

    assert [supplier.name for supplier in suppliers] == ["Community Supplier"]


def test_status_transitions_do_not_change_stock(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment))

    _dispatch(environment, order_id)

    assert service.get_order(context, order_id).status is OrderStatus.DISPATCHED
    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 0
    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_movements")[0][0] == 0


def test_generic_transition_cannot_mark_received(order_environment) -> None:
    environment = order_environment
    order_id = environment["service"].create_order(
        environment["stock_manager"], _draft(environment)
    )
    _dispatch(environment, order_id)

    with pytest.raises(ValidationError, match="receive_order"):
        environment["service"].transition(
            environment["stock_manager"], order_id, OrderStatus.RECEIVED
        )

    assert environment["service"].get_order(
        environment["stock_manager"], order_id
    ).status is OrderStatus.DISPATCHED


def test_illegal_status_transition_rolls_back(order_environment) -> None:
    environment = order_environment
    order_id = environment["service"].create_order(
        environment["stock_manager"], _draft(environment)
    )
    audit_count = _read(environment["path"], "SELECT COUNT(*) FROM audit_log")[0][0]

    with pytest.raises(InvalidTransitionError):
        environment["service"].transition(
            environment["stock_manager"], order_id, OrderStatus.DISPATCHED
        )

    assert _read(
        environment["path"], "SELECT status FROM supplier_orders WHERE id = ?", (order_id,)
    )[0][0] == "PLACED"
    assert _read(environment["path"], "SELECT COUNT(*) FROM audit_log")[0][0] == audit_count


def test_cancel_order_is_terminal_and_does_not_change_stock(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment))

    service.transition(context, order_id, OrderStatus.CANCELLED)

    with pytest.raises(InvalidTransitionError):
        service.transition(context, order_id, OrderStatus.PROCESSING)
    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 0


def test_receive_dispatched_order_adds_stock_movements_and_audit(
    order_environment,
) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment, two_lines=True))
    _dispatch(environment, order_id)
    order = service.get_order(context, order_id)

    service.receive_order(context, order_id, _receipt_for(order))

    received = service.get_order(context, order_id)
    assert received.status is OrderStatus.RECEIVED
    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 2
    movements = _read(
        environment["path"],
        "SELECT delta, order_line_id FROM stock_movements ORDER BY id",
    )
    assert [row[0] for row in movements] == [12, 10]
    assert all(row[1] is not None for row in movements)
    assert _read(
        environment["path"],
        "SELECT COUNT(*) FROM audit_log WHERE action = 'ORDER_RECEIVED'",
    )[0][0] == 1


def test_receive_requires_dispatched_order(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment))
    order = service.get_order(context, order_id)

    with pytest.raises(ValidationError, match="dispatched"):
        service.receive_order(context, order_id, _receipt_for(order))

    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 0


def test_receive_rejects_malformed_direct_input(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment))
    _dispatch(environment, order_id)
    audit_count = _read(environment["path"], "SELECT COUNT(*) FROM audit_log")[0][0]

    with pytest.raises(ValidationError, match="OrderReceipt"):
        service.receive_order(
            context, order_id, "bad receipt"  # type: ignore[arg-type]
        )

    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 0
    assert _read(environment["path"], "SELECT COUNT(*) FROM audit_log")[0][0] == audit_count


def test_receive_rejects_partial_or_wrong_quantity(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment, two_lines=True))
    _dispatch(environment, order_id)
    order = service.get_order(context, order_id)
    first = order.lines[0]

    partial = OrderReceipt(
        [ReceiptLine(first.id, "PART", TODAY + timedelta(days=90), first.quantity)]  # type: ignore[arg-type]
    )
    with pytest.raises(ValidationError, match="every order line"):
        service.receive_order(context, order_id, partial)

    wrong_quantity = _receipt_for(order)
    changed_lines = list(wrong_quantity.lines)
    original = changed_lines[0]
    changed_lines[0] = ReceiptLine(
        original.order_line_id,
        original.lot,
        original.expiry_date,
        original.quantity - 1,
    )
    with pytest.raises(ValidationError, match="ordered quantity"):
        service.receive_order(
            context, order_id, OrderReceipt(changed_lines)  # type: ignore[arg-type]
        )

    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 0
    assert service.get_order(context, order_id).status is OrderStatus.DISPATCHED


def test_receive_rejects_expired_stock(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment))
    _dispatch(environment, order_id)
    order = service.get_order(context, order_id)

    with pytest.raises(ValidationError, match="expired"):
        service.receive_order(
            context,
            order_id,
            _receipt_for(order, expiry=TODAY - timedelta(days=1)),
        )

    assert _read(environment["path"], "SELECT COUNT(*) FROM stock_batches")[0][0] == 0


def test_receipt_conflict_rolls_back_all_lines(order_environment) -> None:
    environment = order_environment
    service = environment["service"]
    context = environment["stock_manager"]
    order_id = service.create_order(context, _draft(environment, two_lines=True))
    _dispatch(environment, order_id)
    order = service.get_order(context, order_id)
    second = order.lines[1]
    connection = connect_database(environment["path"])
    connection.execute(
        """
        INSERT INTO stock_batches(medicine_id, lot, expiry_date, quantity)
        VALUES (?, 'CONFLICT', '2027-06-01', 0)
        """,
        (second.medicine_id,),
    )
    connection.commit()
    connection.close()
    receipt_lines = [
        ReceiptLine(order.lines[0].id, "NEW-FIRST", date(2027, 6, 1), order.lines[0].quantity),
        ReceiptLine(second.id, "CONFLICT", date(2027, 6, 1), second.quantity),
    ]

    with pytest.raises(ConflictError):
        service.receive_order(
            context, order_id, OrderReceipt(receipt_lines)  # type: ignore[arg-type]
        )

    assert _read(
        environment["path"], "SELECT COUNT(*) FROM stock_batches WHERE lot = 'NEW-FIRST'"
    )[0][0] == 0
    assert _read(
        environment["path"], "SELECT status FROM supplier_orders WHERE id = ?", (order_id,)
    )[0][0] == "DISPATCHED"


def test_receipt_audit_failure_rolls_back_stock_and_status(order_environment) -> None:
    environment = order_environment
    base_service = environment["service"]
    context = environment["stock_manager"]
    order_id = base_service.create_order(context, _draft(environment))
    _dispatch(environment, order_id)
    order = base_service.get_order(context, order_id)
    path = environment["path"]
    connection_factory = lambda: connect_database(path)

    class FailingAuditWriter:
        def append(self, *args, **kwargs) -> None:
            raise RuntimeError("forced audit failure")

    failing_service = OrderService(
        unit_of_work_factory=lambda: UnitOfWork(connection_factory),
        order_repository_factory=SQLiteOrderRepository,
        inventory_repository_factory=SQLiteInventoryRepository,
        audit_writer_factory=lambda connection: FailingAuditWriter(),  # type: ignore[arg-type]
        clock=lambda: NOW,
        date_provider=lambda: TODAY,
    )

    with pytest.raises(RuntimeError, match="audit failure"):
        failing_service.receive_order(context, order_id, _receipt_for(order))

    assert _read(path, "SELECT COUNT(*) FROM stock_batches")[0][0] == 0
    assert _read(path, "SELECT COUNT(*) FROM stock_movements")[0][0] == 0
    assert _read(
        path, "SELECT status FROM supplier_orders WHERE id = ?", (order_id,)
    )[0][0] == "DISPATCHED"
