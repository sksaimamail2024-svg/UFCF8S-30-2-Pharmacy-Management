"""Inventory catalogue, batch, adjustment, and archive interface."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ccp.domain import (
    DomainError,
    Medicine,
    Permission,
    StockBatch,
    StockStatus,
    ValidationError,
)
from ccp.repositories import InventoryQuery
from ccp.security import UserContext
from ccp.services import InventoryService


class MedicineDialog(QDialog):
    def __init__(self, medicine: Medicine | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit medicine" if medicine else "Add medicine")
        self.setModal(True)
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit(medicine.name if medicine else "")
        self.name_edit.setObjectName("medicineNameInput")
        self.dosage_edit = QLineEdit(medicine.dosage if medicine else "")
        self.dosage_edit.setObjectName("medicineDosageInput")
        self.purpose_edit = QLineEdit(medicine.purpose if medicine else "")
        self.purpose_edit.setObjectName("medicinePurposeInput")
        self.reorder_spin = QSpinBox()
        self.reorder_spin.setObjectName("medicineReorderInput")
        self.reorder_spin.setRange(0, 1_000_000)
        self.reorder_spin.setValue(medicine.reorder_level if medicine else 10)
        self.restricted_check = QCheckBox("Prescription restricted")
        self.restricted_check.setObjectName("medicineRestrictedInput")
        self.restricted_check.setChecked(medicine.restricted if medicine else False)
        form.addRow("Medicine name *", self.name_edit)
        form.addRow("Dosage *", self.dosage_edit)
        form.addRow("Purpose *", self.purpose_edit)
        form.addRow("Reorder level *", self.reorder_spin)
        form.addRow("", self.restricted_check)
        layout.addLayout(form)
        self.error_label = QLabel("")
        self.error_label.setObjectName("medicineDialogError")
        self.error_label.setStyleSheet("color: #a61b29;")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def medicine(self) -> Medicine:
        return Medicine(
            name=self.name_edit.text(),
            dosage=self.dosage_edit.text(),
            purpose=self.purpose_edit.text(),
            reorder_level=self.reorder_spin.value(),
            restricted=self.restricted_check.isChecked(),
        )

    def accept(self) -> None:
        try:
            self.medicine()
        except ValidationError as error:
            self.error_label.setText(str(error))
            return
        self.error_label.clear()
        super().accept()


class BatchDialog(QDialog):
    def __init__(self, medicine_id: int, parent=None) -> None:
        super().__init__(parent)
        self._medicine_id = medicine_id
        self.setWindowTitle("Add stock batch")
        self.setModal(True)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.lot_edit = QLineEdit()
        self.lot_edit.setObjectName("batchLotInput")
        self.expiry_edit = QDateEdit(QDate.currentDate().addMonths(6))
        self.expiry_edit.setObjectName("batchExpiryInput")
        self.expiry_edit.setCalendarPopup(True)
        self.expiry_edit.setDisplayFormat("yyyy-MM-dd")
        self.quantity_spin = QSpinBox()
        self.quantity_spin.setObjectName("batchQuantityInput")
        self.quantity_spin.setRange(0, 1_000_000)
        self.reason_edit = QLineEdit("Initial stock")
        self.reason_edit.setObjectName("batchReasonInput")
        form.addRow("Lot number *", self.lot_edit)
        form.addRow("Expiry date *", self.expiry_edit)
        form.addRow("Quantity *", self.quantity_spin)
        form.addRow("Reason *", self.reason_edit)
        layout.addLayout(form)
        self.error_label = QLabel("")
        self.error_label.setObjectName("batchDialogError")
        self.error_label.setStyleSheet("color: #a61b29;")
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def batch(self) -> StockBatch:
        return StockBatch(
            medicine_id=self._medicine_id,
            lot=self.lot_edit.text(),
            expiry_date=self.expiry_edit.date().toPython(),
            quantity=self.quantity_spin.value(),
        )

    def reason(self) -> str:
        reason = self.reason_edit.text().strip()
        if not reason:
            raise ValidationError("stock movement reason is required")
        return reason

    def accept(self) -> None:
        try:
            self.batch()
            self.reason()
        except ValidationError as error:
            self.error_label.setText(str(error))
            return
        self.error_label.clear()
        super().accept()


class AdjustmentDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Adjust stock")
        self.setModal(True)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.delta_spin = QSpinBox()
        self.delta_spin.setObjectName("adjustmentDeltaInput")
        self.delta_spin.setRange(-1_000_000, 1_000_000)
        self.reason_edit = QLineEdit()
        self.reason_edit.setObjectName("adjustmentReasonInput")
        form.addRow("Quantity change *", self.delta_spin)
        form.addRow("Reason *", self.reason_edit)
        layout.addLayout(form)
        self.error_label = QLabel("")
        self.error_label.setObjectName("adjustmentDialogError")
        self.error_label.setStyleSheet("color: #a61b29;")
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def adjustment(self) -> tuple[int, str]:
        delta = self.delta_spin.value()
        reason = self.reason_edit.text().strip()
        if delta == 0:
            raise ValidationError("stock adjustment cannot be zero")
        if not reason:
            raise ValidationError("stock movement reason is required")
        return delta, reason

    def accept(self) -> None:
        try:
            self.adjustment()
        except ValidationError as error:
            self.error_label.setText(str(error))
            return
        self.error_label.clear()
        super().accept()


class InventoryPage(QWidget):
    error_occurred = Signal(str)
    inventory_changed = Signal()

    def __init__(
        self, inventory_service: InventoryService, context: UserContext
    ) -> None:
        super().__init__()
        self.setObjectName("inventoryPage")
        self._service = inventory_service
        self._context = context
        self._can_write = context.has(Permission.INVENTORY_WRITE)
        self._selected_medicine_id: int | None = None
        self._selected_batch_id: int | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        heading = QLabel("Inventory")
        heading.setObjectName("pageTitle")
        subtitle = QLabel("Manage catalogue records, batches, and stock alerts.")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(heading)
        layout.addWidget(subtitle)

        filters = QGridLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("inventorySearchInput")
        self.search_edit.setPlaceholderText("Medicine name or dosage")
        self.status_combo = QComboBox()
        self.status_combo.setObjectName("inventoryStatusFilter")
        self.status_combo.addItem("All stock statuses", None)
        self.status_combo.addItem("In stock", StockStatus.IN_STOCK.value)
        self.status_combo.addItem("Low stock", StockStatus.LOW.value)
        self.status_combo.addItem("Out of stock", StockStatus.OUT.value)
        self.alert_combo = QComboBox()
        self.alert_combo.setObjectName("inventoryAlertFilter")
        self.alert_combo.addItem("All expiry states", "all")
        self.alert_combo.addItem("Near expiry", "near")
        self.alert_combo.addItem("Expired batches", "expired")
        self.add_button = QPushButton("+ Add medicine")
        self.add_button.setObjectName("addMedicineButton")
        self.add_button.setEnabled(self._can_write)
        filters.addWidget(self.search_edit, 0, 0)
        filters.addWidget(self.status_combo, 0, 1)
        filters.addWidget(self.alert_combo, 0, 2)
        filters.addWidget(self.add_button, 0, 3)
        filters.setColumnStretch(0, 2)
        filters.setColumnStretch(1, 1)
        filters.setColumnStretch(2, 1)
        layout.addLayout(filters)

        self.medicine_table = QTableWidget(0, 7)
        self.medicine_table.setObjectName("medicineTable")
        self.medicine_table.setHorizontalHeaderLabels(
            [
                "Medicine",
                "Dosage",
                "Usable",
                "Status",
                "Next expiry",
                "Near",
                "Expired",
            ]
        )
        self.medicine_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.medicine_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.medicine_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.medicine_table.setAlternatingRowColors(True)
        self.medicine_table.verticalHeader().setVisible(False)
        medicine_header = self.medicine_table.horizontalHeader()
        medicine_header.setStretchLastSection(False)
        medicine_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 7):
            medicine_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        layout.addWidget(self.medicine_table, 3)

        details_header = QHBoxLayout()
        self.selected_label = QLabel("Select a medicine to view batches.")
        self.selected_label.setObjectName("selectedMedicineLabel")
        details_header.addWidget(self.selected_label)
        details_header.addStretch()
        self.edit_button = QPushButton("Edit record")
        self.edit_button.setObjectName("editMedicineButton")
        self.batch_button = QPushButton("Add batch")
        self.batch_button.setObjectName("addBatchButton")
        self.archive_button = QPushButton("Archive")
        self.archive_button.setObjectName("archiveMedicineButton")
        details_header.addWidget(self.edit_button)
        details_header.addWidget(self.batch_button)
        details_header.addWidget(self.archive_button)
        layout.addLayout(details_header)

        self.batch_table = QTableWidget(0, 3)
        self.batch_table.setObjectName("batchTable")
        self.batch_table.setHorizontalHeaderLabels(["Lot", "Quantity", "Expiry"])
        self.batch_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.batch_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.batch_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.batch_table.verticalHeader().setVisible(False)
        batch_header = self.batch_table.horizontalHeader()
        batch_header.setStretchLastSection(False)
        batch_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        batch_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        batch_header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.batch_table, 2)

        footer = QHBoxLayout()
        self.adjust_button = QPushButton("Adjust selected batch")
        self.adjust_button.setObjectName("adjustBatchButton")
        self.status_label = QLabel("")
        self.status_label.setObjectName("inventoryStatusMessage")
        self.status_label.setStyleSheet("color: #176b3a;")
        footer.addWidget(self.adjust_button)
        footer.addStretch()
        footer.addWidget(self.status_label)
        layout.addLayout(footer)

        self.search_edit.textChanged.connect(self.refresh)
        self.status_combo.currentIndexChanged.connect(self.refresh)
        self.alert_combo.currentIndexChanged.connect(self.refresh)
        self.medicine_table.itemSelectionChanged.connect(
            self._medicine_selection_changed
        )
        self.batch_table.itemSelectionChanged.connect(self._batch_selection_changed)
        self.add_button.clicked.connect(self.add_medicine)
        self.edit_button.clicked.connect(self.edit_selected_medicine)
        self.batch_button.clicked.connect(self.add_batch)
        self.adjust_button.clicked.connect(self.adjust_selected_batch)
        self.archive_button.clicked.connect(self.archive_selected_medicine)
        self._update_action_states()

    def refresh(self) -> None:
        selected_id = self._selected_medicine_id
        try:
            status_value = self.status_combo.currentData()
            query = InventoryQuery(
                search=self.search_edit.text(),
                status=StockStatus(status_value) if status_value else None,
                expiring_only=self.alert_combo.currentData() == "near",
            )
            rows = self._service.list_stock(self._context, query)
            if self.alert_combo.currentData() == "expired":
                rows = [row for row in rows if row.expired_batch_count > 0]
            previous_signal_state = self.medicine_table.blockSignals(True)
            selected_row = None
            try:
                self.medicine_table.setRowCount(len(rows))
                for row_number, stock_row in enumerate(rows):
                    values = (
                        stock_row.medicine_name,
                        stock_row.dosage,
                        str(stock_row.usable_quantity),
                        stock_row.status.value.replace("_", " "),
                        stock_row.next_expiry.isoformat()
                        if stock_row.next_expiry
                        else "-",
                        str(stock_row.expiring_batch_count),
                        str(stock_row.expired_batch_count),
                    )
                    for column, value in enumerate(values):
                        item = QTableWidgetItem(value)
                        if column == 0:
                            item.setData(
                                Qt.ItemDataRole.UserRole, stock_row.medicine_id
                            )
                        self.medicine_table.setItem(row_number, column, item)
                    if stock_row.medicine_id == selected_id:
                        selected_row = row_number
                if selected_row is not None:
                    self.medicine_table.selectRow(selected_row)
            finally:
                self.medicine_table.blockSignals(previous_signal_state)
            if selected_row is not None:
                self._medicine_selection_changed()
            else:
                self._clear_selection()
        except (DomainError, OSError, sqlite3.Error) as error:
            self.medicine_table.setRowCount(0)
            self._clear_selection()
            self._report_error(error)

    def _medicine_selection_changed(self) -> None:
        selected = self.medicine_table.selectedItems()
        if not selected:
            self._clear_selection()
            return
        row = selected[0].row()
        medicine_id = self.medicine_table.item(row, 0).data(
            Qt.ItemDataRole.UserRole
        )
        self._selected_medicine_id = int(medicine_id)
        self._clear_batch_selection()
        try:
            medicine = self._service.get_medicine(
                self._context, self._selected_medicine_id
            )
            self.selected_label.setText(f"{medicine.name} / {medicine.dosage}")
            self._load_batches(self._selected_medicine_id)
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)
        self._update_action_states()

    def _load_batches(self, medicine_id: int) -> None:
        batches = self._service.list_batches(self._context, medicine_id)
        self.batch_table.setRowCount(len(batches))
        for row, batch in enumerate(batches):
            values = (batch.lot, str(batch.quantity), batch.expiry_date.isoformat())
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, batch.id)
                self.batch_table.setItem(row, column, item)
        self._selected_batch_id = None
        self._update_action_states()

    def _clear_batch_selection(self) -> None:
        self._selected_batch_id = None
        self.batch_table.setRowCount(0)
        self._update_action_states()

    def _batch_selection_changed(self) -> None:
        selected = self.batch_table.selectedItems()
        self._selected_batch_id = (
            int(
                self.batch_table.item(selected[0].row(), 0).data(
                    Qt.ItemDataRole.UserRole
                )
            )
            if selected
            else None
        )
        self._update_action_states()

    def _clear_selection(self) -> None:
        self._selected_medicine_id = None
        self._selected_batch_id = None
        self.selected_label.setText("Select a medicine to view batches.")
        self.batch_table.setRowCount(0)
        self._update_action_states()

    def _update_action_states(self) -> None:
        has_medicine = self._selected_medicine_id is not None
        self.edit_button.setEnabled(self._can_write and has_medicine)
        self.batch_button.setEnabled(self._can_write and has_medicine)
        self.archive_button.setEnabled(self._can_write and has_medicine)
        self.adjust_button.setEnabled(
            self._can_write and self._selected_batch_id is not None
        )

    def add_medicine(self) -> None:
        dialog = MedicineDialog(parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self._service.add_medicine(self._context, dialog.medicine())
            self._complete_change("Medicine added.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def edit_selected_medicine(self) -> None:
        if self._selected_medicine_id is None:
            return
        try:
            medicine = self._service.get_medicine(
                self._context, self._selected_medicine_id
            )
            dialog = MedicineDialog(medicine, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            self._service.update_medicine(
                self._context, self._selected_medicine_id, dialog.medicine()
            )
            self._complete_change("Medicine updated.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def add_batch(self) -> None:
        if self._selected_medicine_id is None:
            return
        dialog = BatchDialog(self._selected_medicine_id, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self._service.add_batch(
                self._context, dialog.batch(), dialog.reason()
            )
            self._complete_change("Stock batch added.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def adjust_selected_batch(self) -> None:
        if self._selected_batch_id is None:
            return
        dialog = AdjustmentDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            delta, reason = dialog.adjustment()
            self._service.adjust_stock(
                self._context, self._selected_batch_id, delta, reason
            )
            self._complete_change("Stock adjusted.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def archive_selected_medicine(self) -> None:
        if self._selected_medicine_id is None:
            return
        answer = QMessageBox.question(
            self,
            "Archive medicine",
            "Archive the selected medicine? This is allowed only when no physical stock or open order remains.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._service.archive_medicine(
                self._context, self._selected_medicine_id
            )
            self._complete_change("Medicine archived.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def _complete_change(self, message: str) -> None:
        self.status_label.setText(message)
        self.refresh()
        self.inventory_changed.emit()

    def _report_error(self, error: Exception) -> None:
        self.status_label.clear()
        self.error_occurred.emit(str(error))

