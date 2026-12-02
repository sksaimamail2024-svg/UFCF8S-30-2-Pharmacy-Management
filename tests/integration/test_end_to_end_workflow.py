"""Exact stock-and-order acceptance workflow from creation through persistence."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from ccp.bootstrap import bootstrap_application
from ccp.config import AppConfig
from ccp.db import connect_database
from ccp.domain import (
    Medicine,
    OrderLine,
    OrderReceipt,
    OrderStatus,
    ReceiptLine,
    Role,
    StockBatch,
    StockStatus,
    SupplierOrder,
    ValidationError,
)


TODAY = date(2027, 3, 1)
NOW = datetime(2027, 3, 1, 8, 0, tzinfo=timezone.utc)


def _stock_row(container, context, medicine_id):
    return next(
        row
        for row in container.inventory_service.list_stock(context)
        if row.medicine_id == medicine_id
    )


def test_exact_inventory_and_supplier_order_acceptance_workflow(
    tmp_path: Path,
) -> None:
    config = AppConfig(tmp_path / "acceptance_demo.db", demo_mode=True)
    container = bootstrap_application(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )
    context = container.development_sessions.context_for(Role.STOCK_MANAGER)

    # 1. Create the medicine: it starts out of stock.
    medicine_id = container.inventory_service.add_medicine(
        context,
        Medicine(
            "Paracetamol Test",
            "500 mg",
            "Pain relief",
            reorder_level=10,
            restricted=False,
        ),
    )
    assert _stock_row(container, context, medicine_id).status is StockStatus.OUT

    # 2. Add the initial usable batch.
    first_batch_id = container.inventory_service.add_batch(
        context,
        StockBatch(
            medicine_id,
            "PARA-TEST-001",
            TODAY + timedelta(days=180),
            50,
        ),
        "Initial testing stock",
    )
    assert _stock_row(container, context, medicine_id).usable_quantity == 50

    # 3. Reduce to the low-stock threshold.
    container.inventory_service.adjust_stock(
        context, first_batch_id, -45, "Acceptance workflow usage"
    )
    low_row = _stock_row(container, context, medicine_id)
    assert low_row.usable_quantity == 5
    assert low_row.status is StockStatus.LOW

    # 4. Reject an overdraw without changing persisted stock.
    with pytest.raises(ValidationError, match="negative"):
        container.inventory_service.adjust_stock(
            context, first_batch_id, -10, "Invalid acceptance adjustment"
        )
    assert _stock_row(container, context, medicine_id).usable_quantity == 5

    # 5. Record a £150.00 order without changing stock.
    supplier = container.order_service.list_active_suppliers(context)[0]
    order_id = container.order_service.create_order(
        context,
        SupplierOrder(
            supplier_id=supplier.id,
            created_by=context.user_id,
            lines=(OrderLine(medicine_id, 100, 150),),
        ),
    )
    created = container.order_service.get_order(context, order_id)
    assert created.status is OrderStatus.PLACED
    assert created.total_pence() == 15_000
    assert _stock_row(container, context, medicine_id).usable_quantity == 5

    # 6. Progress to dispatched; neither transition changes stock.
    container.order_service.transition(context, order_id, OrderStatus.PROCESSING)
    assert _stock_row(container, context, medicine_id).usable_quantity == 5
    container.order_service.transition(context, order_id, OrderStatus.DISPATCHED)
    assert _stock_row(container, context, medicine_id).usable_quantity == 5

    # 7. Receive the full order and replenish inventory once.
    dispatched = container.order_service.get_order(context, order_id)
    receipt = OrderReceipt(
        (
            ReceiptLine(
                order_line_id=dispatched.lines[0].id,
                lot="PARA-TEST-002",
                expiry_date=TODAY + timedelta(days=365),
                quantity=100,
            ),
        )
    )
    container.order_service.receive_order(context, order_id, receipt)
    received_row = _stock_row(container, context, medicine_id)
    assert received_row.usable_quantity == 105
    assert received_row.status is StockStatus.IN_STOCK
    assert container.order_service.get_order(context, order_id).status is OrderStatus.RECEIVED

    # 8. A duplicate receipt is rejected without adding stock again.
    with pytest.raises(ValidationError, match="dispatched"):
        container.order_service.receive_order(context, order_id, receipt)
    assert _stock_row(container, context, medicine_id).usable_quantity == 105

    connection = connect_database(config.database_path)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM stock_movements WHERE order_line_id = ?",
            (dispatched.lines[0].id,),
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action = 'ORDER_RECEIVED' AND target_id = ?",
            (order_id,),
        ).fetchone()[0] == 1
    finally:
        connection.close()

    # 9. Re-bootstrap the same database and verify persistence.
    reopened = bootstrap_application(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )
    reopened_context = reopened.development_sessions.context_for(Role.STOCK_MANAGER)
    persisted = reopened.inventory_service.get_medicine(
        reopened_context, medicine_id
    )
    assert persisted.name == "Paracetamol Test"
    assert len(reopened.inventory_service.list_batches(reopened_context, medicine_id)) == 2
    assert _stock_row(reopened, reopened_context, medicine_id).usable_quantity == 105
    assert reopened.order_service.get_order(
        reopened_context, order_id
    ).status is OrderStatus.RECEIVED
