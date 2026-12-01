from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
)

import ccp.ui.inventory as inventory_module
from ccp.bootstrap import bootstrap_application
from ccp.config import AppConfig
from ccp.domain import (
    Medicine,
    Role,
    StockBatch,
    StockStatus,
    ValidationError,
)
from ccp.ui.inventory import (
    AdjustmentDialog,
    BatchDialog,
    InventoryPage,
    MedicineDialog,
)


TODAY = date(2027, 3, 1)
NOW = datetime(2027, 3, 1, 8, 0, tzinfo=timezone.utc)


@pytest.fixture
def inventory_gui(tmp_path: Path):
    config = AppConfig(tmp_path / "inventory_demo.db", demo_mode=True)
    container = bootstrap_application(
        config, clock=lambda: NOW, date_provider=lambda: TODAY
    )
    stock_manager = container.development_sessions.context_for(Role.STOCK_MANAGER)
    counter = container.development_sessions.context_for(
        Role.MEDICINE_COUNTER_ASSISTANT
    )
    return container, stock_manager, counter


def _select_medicine(page: InventoryPage, name: str) -> None:
    table = page.findChild(QTableWidget, "medicineTable")
    for row in range(table.rowCount()):
        if table.item(row, 0).text() == name:
            table.selectRow(row)
            return
    raise AssertionError(f"medicine row was not found: {name}")


def test_inventory_page_search_and_filters(qtbot, inventory_gui) -> None:
    container, context, _ = inventory_gui
    page = InventoryPage(container.inventory_service, context)
    qtbot.addWidget(page)
    page.show()
    page.refresh()
    table = page.findChild(QTableWidget, "medicineTable")
    assert table.rowCount() == 5

    page.findChild(QLineEdit, "inventorySearchInput").setText("Low Stock")
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == "Demo Low Stock"

    page.findChild(QLineEdit, "inventorySearchInput").clear()
    status = page.findChild(QComboBox, "inventoryStatusFilter")
    status.setCurrentIndex(status.findData(StockStatus.OUT.value))
    assert table.rowCount() == 2

    status.setCurrentIndex(0)
    alert = page.findChild(QComboBox, "inventoryAlertFilter")
    alert.setCurrentIndex(alert.findData("expired"))
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == "Demo Expired Stock"


def test_inventory_selection_loads_batches_and_write_permissions(
    qtbot, inventory_gui
) -> None:
    container, stock_manager, counter = inventory_gui
    page = InventoryPage(container.inventory_service, stock_manager)
    qtbot.addWidget(page)
    page.refresh()
    _select_medicine(page, "Demo Low Stock")

    assert page.findChild(QTableWidget, "batchTable").rowCount() == 1
    assert page.findChild(QPushButton, "editMedicineButton").isEnabled()
    assert page.findChild(QPushButton, "addBatchButton").isEnabled()

    read_only = InventoryPage(container.inventory_service, counter)
    qtbot.addWidget(read_only)
    read_only.refresh()
    _select_medicine(read_only, "Demo Low Stock")
    assert not read_only.findChild(QPushButton, "addMedicineButton").isEnabled()
    assert not read_only.findChild(QPushButton, "editMedicineButton").isEnabled()
    assert not read_only.findChild(QPushButton, "addBatchButton").isEnabled()
    assert not read_only.findChild(QPushButton, "archiveMedicineButton").isEnabled()


def test_inventory_dialogs_keep_invalid_values_for_correction(qtbot) -> None:
    medicine = MedicineDialog()
    qtbot.addWidget(medicine)
    medicine.accept()
    assert "required" in medicine.findChild(QLabel, "medicineDialogError").text()
    assert medicine.result() != QDialog.DialogCode.Accepted
    medicine.name_edit.setText("Valid Medicine")
    medicine.dosage_edit.setText("10 mg")
    medicine.purpose_edit.setText("Demonstration")
    medicine.accept()
    assert medicine.result() == QDialog.DialogCode.Accepted

    batch = BatchDialog(1)
    qtbot.addWidget(batch)
    batch.accept()
    assert "required" in batch.findChild(QLabel, "batchDialogError").text()

    adjustment = AdjustmentDialog()
    qtbot.addWidget(adjustment)
    adjustment.accept()
    assert "cannot be zero" in adjustment.findChild(
        QLabel, "adjustmentDialogError"
    ).text()


def test_page_adds_edits_and_archives_empty_medicine(
    qtbot, inventory_gui, monkeypatch: pytest.MonkeyPatch
) -> None:
    container, context, _ = inventory_gui
    page = InventoryPage(container.inventory_service, context)
    qtbot.addWidget(page)
    page.refresh()

    class AddDialog:
        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def medicine(self):
            return Medicine("GUI Medicine", "8 mg", "GUI test", 3)

    monkeypatch.setattr(inventory_module, "MedicineDialog", AddDialog)
    page.add_medicine()
    assert page.medicine_table.rowCount() == 6
    assert page.status_label.text() == "Medicine added."

    _select_medicine(page, "GUI Medicine")

    class EditDialog(AddDialog):
        def medicine(self):
            return Medicine("GUI Medicine Updated", "8 mg", "Updated", 4)

    monkeypatch.setattr(inventory_module, "MedicineDialog", EditDialog)
    page.edit_selected_medicine()
    assert any(
        page.medicine_table.item(row, 0).text() == "GUI Medicine Updated"
        for row in range(page.medicine_table.rowCount())
    )

    _select_medicine(page, "GUI Medicine Updated")
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    page.archive_selected_medicine()
    assert page.medicine_table.rowCount() == 5
    assert page.status_label.text() == "Medicine archived."


def test_page_adds_and_adjusts_batch(
    qtbot, inventory_gui, monkeypatch: pytest.MonkeyPatch
) -> None:
    container, context, _ = inventory_gui
    page = InventoryPage(container.inventory_service, context)
    qtbot.addWidget(page)
    page.refresh()
    _select_medicine(page, "Demo Out of Stock")
    medicine_id = page._selected_medicine_id

    class FakeBatchDialog:
        def __init__(self, selected_medicine_id, parent=None):
            assert selected_medicine_id == medicine_id

        def exec(self):
            return QDialog.DialogCode.Accepted

        def batch(self):
            return StockBatch(
                medicine_id,
                "GUI-BATCH",
                TODAY + timedelta(days=90),
                5,
            )

        def reason(self):
            return "GUI opening balance"

    monkeypatch.setattr(inventory_module, "BatchDialog", FakeBatchDialog)
    page.add_batch()
    assert page.batch_table.rowCount() == 1
    assert page.batch_table.item(0, 1).text() == "5"
    page.batch_table.selectRow(0)

    class FakeAdjustmentDialog:
        def __init__(self, parent=None):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

        def adjustment(self):
            return -2, "GUI count correction"

    monkeypatch.setattr(
        inventory_module, "AdjustmentDialog", FakeAdjustmentDialog
    )
    page.adjust_selected_batch()
    assert page.batch_table.item(0, 1).text() == "3"
    assert page.status_label.text() == "Stock adjusted."


def test_archive_failure_emits_error_without_removing_record(
    qtbot, inventory_gui, monkeypatch: pytest.MonkeyPatch
) -> None:
    container, context, _ = inventory_gui
    page = InventoryPage(container.inventory_service, context)
    qtbot.addWidget(page)
    page.refresh()
    _select_medicine(page, "Demo In Stock")
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )

    with qtbot.waitSignal(page.error_occurred, timeout=1000) as signal:
        page.archive_selected_medicine()

    assert "physical stock" in signal.args[0]
    assert any(
        page.medicine_table.item(row, 0).text() == "Demo In Stock"
        for row in range(page.medicine_table.rowCount())
    )


def test_refresh_failure_restores_signals_and_clears_stale_table(
    qtbot, inventory_gui, monkeypatch: pytest.MonkeyPatch
) -> None:
    container, context, _ = inventory_gui
    page = InventoryPage(container.inventory_service, context)
    qtbot.addWidget(page)
    page.refresh()
    assert page.medicine_table.rowCount() == 5

    monkeypatch.setattr(
        container.inventory_service,
        "list_stock",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            ValidationError("stock refresh failed")
        ),
    )

    with qtbot.waitSignal(page.error_occurred, timeout=1000):
        page.refresh()

    assert page.medicine_table.rowCount() == 0
    assert page.medicine_table.signalsBlocked() is False
    assert page._selected_medicine_id is None
    assert not page.adjust_button.isEnabled()


def test_batch_load_failure_clears_previous_batch_selection(
    qtbot, inventory_gui, monkeypatch: pytest.MonkeyPatch
) -> None:
    container, context, _ = inventory_gui
    page = InventoryPage(container.inventory_service, context)
    qtbot.addWidget(page)
    page.refresh()
    _select_medicine(page, "Demo Low Stock")
    page.batch_table.selectRow(0)
    assert page._selected_batch_id is not None
    assert page.adjust_button.isEnabled()
    page.status_label.setText("Previous success")

    original = container.inventory_service.list_batches

    def failing_batches(selected_context, medicine_id):
        medicine = container.inventory_service.get_medicine(
            selected_context, medicine_id
        )
        if medicine.name == "Demo In Stock":
            raise ValidationError("batch load failed")
        return original(selected_context, medicine_id)

    monkeypatch.setattr(
        container.inventory_service, "list_batches", failing_batches
    )

    with qtbot.waitSignal(page.error_occurred, timeout=1000) as signal:
        _select_medicine(page, "Demo In Stock")

    assert signal.args == ["batch load failed"]
    assert page.batch_table.rowCount() == 0
    assert page._selected_batch_id is None
    assert not page.adjust_button.isEnabled()
    assert page.status_label.text() == ""
