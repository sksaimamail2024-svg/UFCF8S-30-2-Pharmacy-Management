from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QComboBox, QDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget,
)

import ccp.ui.orders as orders_module
from ccp.bootstrap import bootstrap_application
from ccp.config import AppConfig
from ccp.domain import (
    Medicine, OrderLine, OrderReceipt, OrderStatus, ReceiptLine, Role,
    SupplierOrder, ValidationError,
)
from ccp.ui.orders import OrderEntryDialog, OrderPage, ReceiptDialog


TODAY = date(2027, 3, 1)
NOW = datetime(2027, 3, 1, 8, 0, tzinfo=timezone.utc)


@pytest.fixture
def order_gui(tmp_path: Path):
    container = bootstrap_application(
        AppConfig(tmp_path / "orders_demo.db", demo_mode=True),
        clock=lambda: NOW,
        date_provider=lambda: TODAY,
    )
    sessions = container.development_sessions
    return (
        container,
        sessions.context_for(Role.STOCK_MANAGER),
        sessions.context_for(Role.FINANCE_MANAGER),
    )


def _select_status(page: OrderPage, status: str) -> None:
    for row in range(page.order_table.rowCount()):
        if page.order_table.item(row, 2).text() == status:
            page.order_table.selectRow(row)
            return
    raise AssertionError(f"order status was not found: {status}")


def test_order_page_search_filter_details_and_permissions(qtbot, order_gui) -> None:
    container, manager, finance = order_gui
    page = OrderPage(container.order_service, container.inventory_service, manager)
    qtbot.addWidget(page)
    page.refresh()
    assert page.order_table.rowCount() == 3
    page.search_edit.setText("Supplier Two")
    assert page.order_table.rowCount() == 1
    page.search_edit.clear()
    page.status_combo.setCurrentIndex(page.status_combo.findData(OrderStatus.DISPATCHED.value))
    assert page.order_table.rowCount() == 1
    page.order_table.selectRow(0)
    assert page.line_table.rowCount() == 1
    assert page.receive_button.isEnabled()

    read_only = OrderPage(container.order_service, container.inventory_service, finance)
    qtbot.addWidget(read_only)
    read_only.refresh()
    _select_status(read_only, "Placed")
    assert not read_only.add_button.isEnabled()
    assert not read_only.advance_button.isEnabled()
    assert not read_only.cancel_button.isEnabled()
    assert not read_only.receive_button.isEnabled()


def test_order_entry_dialog_validates_empty_and_duplicate_lines(qtbot, order_gui) -> None:
    container, manager, _ = order_gui
    suppliers = container.order_service.list_active_suppliers(manager)
    medicines = [(row.medicine_id, row.medicine_name) for row in container.inventory_service.list_stock(manager)]
    dialog = OrderEntryDialog(suppliers, medicines, manager.user_id)
    qtbot.addWidget(dialog)
    dialog._remove_line(dialog.line_table.cellWidget(0, 3))
    dialog.accept()
    assert "at least one line" in dialog.error_label.text()
    dialog.add_line()
    dialog.add_line()
    dialog.line_table.cellWidget(0, 1).setValue(2)
    dialog.line_table.cellWidget(0, 2).setValue(1.50)
    assert dialog.total_label.text() == "Total: £3.00"
    dialog.accept()
    assert "repeat" in dialog.error_label.text()
    second = dialog.line_table.cellWidget(1, 0)
    second.setCurrentIndex(1)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert len(dialog.order().lines) == 2


def test_receipt_dialog_requires_every_lot(qtbot, order_gui) -> None:
    container, manager, _ = order_gui
    dispatched = next(row for row in container.order_service.list_orders(manager) if row.status is OrderStatus.DISPATCHED)
    order = container.order_service.get_order(manager, dispatched.order_id)
    dialog = ReceiptDialog(order, {})
    qtbot.addWidget(dialog)
    dialog.accept()
    assert "lot is required" in dialog.error_label.text()
    dialog.line_table.cellWidget(0, 2).setText("GUI-LOT")
    dialog.line_table.cellWidget(0, 3).setDate(TODAY + timedelta(days=90))
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.receipt().lines[0].quantity == order.lines[0].quantity


def test_page_records_advances_and_cancels_order(qtbot, order_gui, monkeypatch) -> None:
    container, manager, _ = order_gui
    page = OrderPage(container.order_service, container.inventory_service, manager)
    qtbot.addWidget(page)
    page.refresh()
    supplier = container.order_service.list_active_suppliers(manager)[0]
    medicine = container.inventory_service.list_stock(manager)[0]

    class FakeOrderDialog:
        def __init__(self, *args, **kwargs): pass
        def exec(self): return QDialog.DialogCode.Accepted
        def order(self):
            return SupplierOrder(supplier.id, manager.user_id, (OrderLine(medicine.medicine_id, 2, 150),))

    monkeypatch.setattr(orders_module, "OrderEntryDialog", FakeOrderDialog)
    page.record_order()
    assert page.order_table.rowCount() == 4
    assert page.status_label.text().endswith("recorded.")
    assert page._selected_order.status is OrderStatus.PLACED
    page.advance_selected_order()
    assert page._selected_order.status is OrderStatus.PROCESSING
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    page.cancel_selected_order()
    assert page._selected_order.status is OrderStatus.CANCELLED
    assert page.status_label.text() == "Order cancelled."


def test_page_receives_dispatched_order_and_creates_stock(qtbot, order_gui, monkeypatch) -> None:
    container, manager, _ = order_gui
    page = OrderPage(container.order_service, container.inventory_service, manager)
    qtbot.addWidget(page)
    page.refresh()
    _select_status(page, "Dispatched")
    order = page._selected_order
    before = container.inventory_service.get_medicine(manager, order.lines[0].medicine_id)

    class FakeReceiptDialog:
        def __init__(self, selected, names, parent=None): self.selected = selected
        def exec(self): return QDialog.DialogCode.Accepted
        def receipt(self):
            return OrderReceipt(tuple(ReceiptLine(line.id, f"GUI-{line.id}", TODAY + timedelta(days=90), line.quantity) for line in self.selected.lines))

    monkeypatch.setattr(orders_module, "ReceiptDialog", FakeReceiptDialog)
    with qtbot.waitSignal(page.orders_changed, timeout=1000) as signal:
        page.receive_selected_order()
    assert signal.args == [True]
    assert page._selected_order.status is OrderStatus.RECEIVED
    batches = container.inventory_service.list_batches(manager, before.id)
    assert any(batch.lot.startswith("GUI-") for batch in batches)


def test_refresh_and_detail_failures_clear_stale_state(qtbot, order_gui, monkeypatch) -> None:
    container, manager, _ = order_gui
    page = OrderPage(container.order_service, container.inventory_service, manager)
    qtbot.addWidget(page)
    page.refresh()
    _select_status(page, "Placed")
    assert page._selected_order_id is not None
    page.status_label.setText("Previous success")
    monkeypatch.setattr(container.order_service, "get_order", lambda *args: (_ for _ in ()).throw(ValidationError("detail failed")))
    with qtbot.waitSignal(page.error_occurred, timeout=1000):
        page._selection_changed()
    assert page._selected_order_id is None
    assert page.line_table.rowCount() == 0
    assert page.status_label.text() == ""

    monkeypatch.setattr(container.order_service, "list_orders", lambda *args: (_ for _ in ()).throw(ValidationError("refresh failed")))
    with qtbot.waitSignal(page.error_occurred, timeout=1000):
        page.refresh()
    assert page.order_table.rowCount() == 0
    assert page.order_table.signalsBlocked() is False


def test_cancelled_order_keeps_archived_medicine_identity(qtbot, order_gui) -> None:
    container, manager, _ = order_gui
    medicine_id = container.inventory_service.add_medicine(
        manager, Medicine("Historical GUI Medicine", "7 mg", "History test", 0)
    )
    supplier = container.order_service.list_active_suppliers(manager)[0]
    order_id = container.order_service.create_order(
        manager,
        SupplierOrder(
            supplier.id,
            manager.user_id,
            (OrderLine(medicine_id, 1, 99),),
        ),
    )
    container.order_service.transition(manager, order_id, OrderStatus.CANCELLED)
    container.inventory_service.archive_medicine(manager, medicine_id)

    page = OrderPage(container.order_service, container.inventory_service, manager)
    qtbot.addWidget(page)
    page.search_edit.setText(str(order_id))
    page.refresh()
    page.order_table.selectRow(0)

    assert page.line_table.item(0, 0).text() == "Historical GUI Medicine / 7 mg"
