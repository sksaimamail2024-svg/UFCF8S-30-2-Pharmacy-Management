"""Supplier-order screens and dialogs."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ccp.domain import (
    DomainError, OrderLine, OrderReceipt, OrderStatus, Permission, ReceiptLine,
    Supplier, SupplierOrder, ValidationError,
)
from ccp.repositories import OrderQuery
from ccp.security import UserContext
from ccp.services import InventoryService, OrderService


class OrderEntryDialog(QDialog):
    """Collect a supplier and one or more medicine lines."""

    def __init__(self, suppliers: list[Supplier], medicines: list[tuple[int, str]], created_by: int, parent=None) -> None:
        super().__init__(parent)
        self._medicines = medicines
        self._created_by = created_by
        self.setWindowTitle("Record supplier order")
        self.setModal(True)
        self.resize(690, 430)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.supplier_combo = QComboBox()
        self.supplier_combo.setObjectName("orderSupplierInput")
        for supplier in suppliers:
            self.supplier_combo.addItem(supplier.name, supplier.id)
        form.addRow("Supplier *", self.supplier_combo)
        layout.addLayout(form)
        line_header = QHBoxLayout()
        line_header.addWidget(QLabel("Order lines"))
        line_header.addStretch()
        self.add_line_button = QPushButton("+ Add line")
        self.add_line_button.setObjectName("addOrderLineButton")
        line_header.addWidget(self.add_line_button)
        layout.addLayout(line_header)
        self.line_table = QTableWidget(0, 4)
        self.line_table.setObjectName("orderLineInputTable")
        self.line_table.setHorizontalHeaderLabels(["Medicine", "Quantity", "Unit cost (GBP)", ""])
        self.line_table.verticalHeader().setVisible(False)
        self.line_table.verticalHeader().setDefaultSectionSize(36)
        header = self.line_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.line_table)
        self.total_label = QLabel("Total: £0.00")
        self.total_label.setObjectName("orderDraftTotal")
        self.total_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.total_label)
        self.error_label = QLabel("")
        self.error_label.setObjectName("orderDialogError")
        self.error_label.setStyleSheet("color: #a61b29;")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.add_line_button.clicked.connect(self.add_line)
        self.add_line()

    def add_line(self) -> None:
        row = self.line_table.rowCount()
        self.line_table.insertRow(row)
        medicine = QComboBox()
        medicine.setObjectName(f"orderMedicineInput{row}")
        for medicine_id, label in self._medicines:
            medicine.addItem(label, medicine_id)
        quantity = QSpinBox()
        quantity.setObjectName(f"orderQuantityInput{row}")
        quantity.setRange(1, 1_000_000)
        cost = QDoubleSpinBox()
        cost.setObjectName(f"orderCostInput{row}")
        cost.setRange(0, 1_000_000)
        cost.setDecimals(2)
        cost.setPrefix("£")
        remove = QPushButton("Remove")
        remove.setObjectName(f"removeOrderLineButton{row}")
        remove.setMinimumWidth(78)
        remove.clicked.connect(lambda checked=False, button=remove: self._remove_line(button))
        quantity.valueChanged.connect(self._update_total)
        cost.valueChanged.connect(self._update_total)
        self.line_table.setCellWidget(row, 0, medicine)
        self.line_table.setCellWidget(row, 1, quantity)
        self.line_table.setCellWidget(row, 2, cost)
        self.line_table.setCellWidget(row, 3, remove)
        self._update_total()

    def _remove_line(self, button: QPushButton) -> None:
        for row in range(self.line_table.rowCount()):
            if self.line_table.cellWidget(row, 3) is button:
                self.line_table.removeRow(row)
                self._update_total()
                break

    def _update_total(self) -> None:
        total_pence = 0
        for row in range(self.line_table.rowCount()):
            quantity = self.line_table.cellWidget(row, 1)
            cost = self.line_table.cellWidget(row, 2)
            if isinstance(quantity, QSpinBox) and isinstance(cost, QDoubleSpinBox):
                total_pence += quantity.value() * round(cost.value() * 100)
        self.total_label.setText(f"Total: £{total_pence / 100:,.2f}")

    def order(self) -> SupplierOrder:
        supplier_id = self.supplier_combo.currentData()
        if supplier_id is None:
            raise ValidationError("an active supplier is required")
        lines: list[OrderLine] = []
        for row in range(self.line_table.rowCount()):
            medicine = self.line_table.cellWidget(row, 0)
            quantity = self.line_table.cellWidget(row, 1)
            cost = self.line_table.cellWidget(row, 2)
            if not isinstance(medicine, QComboBox) or medicine.currentData() is None:
                raise ValidationError("an active medicine is required for every line")
            assert isinstance(quantity, QSpinBox) and isinstance(cost, QDoubleSpinBox)
            lines.append(OrderLine(int(medicine.currentData()), quantity.value(), round(cost.value() * 100)))
        return SupplierOrder(int(supplier_id), self._created_by, tuple(lines))

    def accept(self) -> None:
        try:
            self.order()
        except ValidationError as error:
            self.error_label.setText(str(error))
            return
        self.error_label.clear()
        super().accept()


class ReceiptDialog(QDialog):
    """Collect lot and expiry data for every line in a dispatched order."""

    def __init__(self, order: SupplierOrder, medicine_names: dict[int, str], parent=None) -> None:
        super().__init__(parent)
        self._order = order
        self.setWindowTitle(f"Receive order #{order.id}")
        self.setModal(True)
        self.resize(650, 360)
        layout = QVBoxLayout(self)
        explanation = QLabel("Enter a lot and expiry date for every line. Partial receipt is not supported.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        self.line_table = QTableWidget(len(order.lines), 4)
        self.line_table.setObjectName("receiptLineTable")
        self.line_table.setHorizontalHeaderLabels(["Medicine", "Quantity", "Lot", "Expiry"])
        self.line_table.verticalHeader().setVisible(False)
        self.line_table.verticalHeader().setDefaultSectionSize(36)
        header = self.line_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        for row, line in enumerate(order.lines):
            self.line_table.setItem(row, 0, QTableWidgetItem(medicine_names.get(line.medicine_id, f"Medicine {line.medicine_id}")))
            self.line_table.setItem(row, 1, QTableWidgetItem(str(line.quantity)))
            lot = QLineEdit()
            lot.setObjectName(f"receiptLotInput{row}")
            expiry = QDateEdit(QDate.currentDate().addMonths(6))
            expiry.setObjectName(f"receiptExpiryInput{row}")
            expiry.setMinimumWidth(120)
            expiry.setCalendarPopup(True)
            expiry.setDisplayFormat("yyyy-MM-dd")
            self.line_table.setCellWidget(row, 2, lot)
            self.line_table.setCellWidget(row, 3, expiry)
        layout.addWidget(self.line_table)
        self.error_label = QLabel("")
        self.error_label.setObjectName("receiptDialogError")
        self.error_label.setStyleSheet("color: #a61b29;")
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Confirm receipt")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def receipt(self) -> OrderReceipt:
        lines: list[ReceiptLine] = []
        for row, order_line in enumerate(self._order.lines):
            lot = self.line_table.cellWidget(row, 2)
            expiry = self.line_table.cellWidget(row, 3)
            assert isinstance(lot, QLineEdit) and isinstance(expiry, QDateEdit)
            lines.append(ReceiptLine(int(order_line.id), lot.text(), expiry.date().toPython(), order_line.quantity))
        return OrderReceipt(tuple(lines))

    def accept(self) -> None:
        try:
            self.receipt()
        except ValidationError as error:
            self.error_label.setText(str(error))
            return
        self.error_label.clear()
        super().accept()


class OrderPage(QWidget):
    error_occurred = Signal(str)
    orders_changed = Signal(bool)

    def __init__(self, order_service: OrderService, inventory_service: InventoryService, context: UserContext) -> None:
        super().__init__()
        self.setObjectName("orderPage")
        self._order_service = order_service
        self._inventory_service = inventory_service
        self._context = context
        self._can_write = context.has(Permission.ORDER_WRITE)
        self._selected_order_id: int | None = None
        self._selected_order: SupplierOrder | None = None
        self._medicine_names: dict[int, str] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        heading = QLabel("Supplier orders")
        heading.setObjectName("pageTitle")
        subtitle = QLabel("Record, track, cancel, and receive supplier orders.")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(heading)
        layout.addWidget(subtitle)
        filters = QGridLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("orderSearchInput")
        self.search_edit.setPlaceholderText("Order number or supplier")
        self.status_combo = QComboBox()
        self.status_combo.setObjectName("orderStatusFilter")
        self.status_combo.addItem("All statuses", None)
        for status in OrderStatus:
            self.status_combo.addItem(status.value.title(), status.value)
        self.add_button = QPushButton("+ Record order")
        self.add_button.setObjectName("recordOrderButton")
        self.add_button.setEnabled(self._can_write)
        filters.addWidget(self.search_edit, 0, 0)
        filters.addWidget(self.status_combo, 0, 1)
        filters.addWidget(self.add_button, 0, 2)
        filters.setColumnStretch(0, 2)
        filters.setColumnStretch(1, 1)
        layout.addLayout(filters)
        self.order_table = QTableWidget(0, 5)
        self.order_table.setObjectName("orderTable")
        self.order_table.setHorizontalHeaderLabels(["Order", "Supplier", "Status", "Total", "Created"])
        self.order_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.order_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.order_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.order_table.setAlternatingRowColors(True)
        self.order_table.verticalHeader().setVisible(False)
        header = self.order_table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in (0, 2, 3, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.order_table, 3)
        details = QHBoxLayout()
        self.selected_label = QLabel("Select an order to view its lines.")
        self.selected_label.setObjectName("selectedOrderLabel")
        details.addWidget(self.selected_label)
        details.addStretch()
        self.advance_button = QPushButton("Advance status")
        self.advance_button.setObjectName("advanceOrderButton")
        self.cancel_button = QPushButton("Cancel order")
        self.cancel_button.setObjectName("cancelOrderButton")
        self.receive_button = QPushButton("Confirm receipt")
        self.receive_button.setObjectName("receiveOrderButton")
        details.addWidget(self.advance_button)
        details.addWidget(self.cancel_button)
        details.addWidget(self.receive_button)
        layout.addLayout(details)
        self.line_table = QTableWidget(0, 4)
        self.line_table.setObjectName("orderDetailTable")
        self.line_table.setHorizontalHeaderLabels(["Medicine", "Quantity", "Unit cost", "Subtotal"])
        self.line_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.line_table.verticalHeader().setVisible(False)
        line_header = self.line_table.horizontalHeader()
        line_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 4):
            line_header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.line_table, 2)
        self.status_label = QLabel("")
        self.status_label.setObjectName("orderStatusMessage")
        self.status_label.setStyleSheet("color: #176b3a;")
        layout.addWidget(self.status_label, alignment=Qt.AlignmentFlag.AlignRight)
        self.search_edit.textChanged.connect(self.refresh)
        self.status_combo.currentIndexChanged.connect(self.refresh)
        self.order_table.itemSelectionChanged.connect(self._selection_changed)
        self.add_button.clicked.connect(self.record_order)
        self.advance_button.clicked.connect(self.advance_selected_order)
        self.cancel_button.clicked.connect(self.cancel_selected_order)
        self.receive_button.clicked.connect(self.receive_selected_order)
        self._update_action_states()

    def refresh(self) -> None:
        selected_id = self._selected_order_id
        try:
            status_value = self.status_combo.currentData()
            rows = self._order_service.list_orders(self._context, OrderQuery(search=self.search_edit.text(), status=OrderStatus(status_value) if status_value else None))
            previous = self.order_table.blockSignals(True)
            selected_row = None
            try:
                self.order_table.setRowCount(len(rows))
                for row_number, order in enumerate(rows):
                    values = (f"#{order.order_id}", order.supplier_name, order.status.value.title(), self._money(order.total_pence), order.created_at.date().isoformat())
                    for column, value in enumerate(values):
                        item = QTableWidgetItem(value)
                        if column == 0:
                            item.setData(Qt.ItemDataRole.UserRole, order.order_id)
                        self.order_table.setItem(row_number, column, item)
                    if order.order_id == selected_id:
                        selected_row = row_number
                if selected_row is not None:
                    self.order_table.selectRow(selected_row)
            finally:
                self.order_table.blockSignals(previous)
            if selected_row is not None:
                self._selection_changed()
            else:
                self._clear_selection()
        except (DomainError, OSError, sqlite3.Error) as error:
            self.order_table.setRowCount(0)
            self._clear_selection()
            self._report_error(error)

    def _selection_changed(self) -> None:
        selected = self.order_table.selectedItems()
        if not selected:
            self._clear_selection()
            return
        order_id = self.order_table.item(selected[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        self._selected_order_id = int(order_id)
        try:
            self._selected_order = self._order_service.get_order(self._context, self._selected_order_id)
            self._load_medicine_names()
            self._render_details()
        except (DomainError, OSError, sqlite3.Error) as error:
            self._clear_selection()
            self._report_error(error)

    def _load_medicine_names(self) -> None:
        rows = self._inventory_service.list_stock(self._context)
        self._medicine_names = {row.medicine_id: f"{row.medicine_name} / {row.dosage}" for row in rows}
        if self._selected_order is None:
            return
        missing_ids = {
            line.medicine_id
            for line in self._selected_order.lines
            if line.medicine_id not in self._medicine_names
        }
        for medicine_id in missing_ids:
            medicine = self._inventory_service.get_medicine(
                self._context, medicine_id
            )
            self._medicine_names[medicine_id] = (
                f"{medicine.name} / {medicine.dosage}"
            )

    def _render_details(self) -> None:
        order = self._selected_order
        if order is None:
            self._clear_selection()
            return
        self.selected_label.setText(f"Order #{order.id}  |  {order.status.value.title()}  |  {len(order.lines)} line(s)")
        self.line_table.setRowCount(len(order.lines))
        for row, line in enumerate(order.lines):
            values = (self._medicine_names.get(line.medicine_id, f"Medicine {line.medicine_id}"), str(line.quantity), self._money(line.unit_cost_pence), self._money(line.subtotal_pence()))
            for column, value in enumerate(values):
                self.line_table.setItem(row, column, QTableWidgetItem(value))
        self._update_action_states()

    def _clear_selection(self) -> None:
        self._selected_order_id = None
        self._selected_order = None
        self.selected_label.setText("Select an order to view its lines.")
        self.line_table.setRowCount(0)
        self._update_action_states()

    def _update_action_states(self) -> None:
        status = self._selected_order.status if self._selected_order else None
        next_status = {OrderStatus.PLACED: OrderStatus.PROCESSING, OrderStatus.PROCESSING: OrderStatus.DISPATCHED}.get(status)
        self.advance_button.setText(f"Mark {next_status.value.title()}" if next_status else "Advance status")
        self.advance_button.setEnabled(self._can_write and next_status is not None)
        self.cancel_button.setEnabled(self._can_write and status in {OrderStatus.PLACED, OrderStatus.PROCESSING})
        self.receive_button.setEnabled(self._can_write and status is OrderStatus.DISPATCHED)

    def record_order(self) -> None:
        try:
            suppliers = self._order_service.list_active_suppliers(self._context)
            stock = self._inventory_service.list_stock(self._context)
            medicines = [(row.medicine_id, f"{row.medicine_name} / {row.dosage}") for row in stock]
            dialog = OrderEntryDialog(suppliers, medicines, self._context.user_id, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            order_id = self._order_service.create_order(self._context, dialog.order())
            self._selected_order_id = order_id
            self._complete_change(f"Order #{order_id} recorded.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def advance_selected_order(self) -> None:
        if self._selected_order_id is None or self._selected_order is None:
            return
        next_status = {OrderStatus.PLACED: OrderStatus.PROCESSING, OrderStatus.PROCESSING: OrderStatus.DISPATCHED}.get(self._selected_order.status)
        if next_status is None:
            return
        try:
            self._order_service.transition(self._context, self._selected_order_id, next_status)
            self._complete_change(f"Order marked {next_status.value.title()}.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def cancel_selected_order(self) -> None:
        if self._selected_order_id is None:
            return
        answer = QMessageBox.question(self, "Cancel order", f"Cancel order #{self._selected_order_id}? This cannot be undone.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._order_service.transition(self._context, self._selected_order_id, OrderStatus.CANCELLED)
            self._complete_change("Order cancelled.")
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def receive_selected_order(self) -> None:
        if self._selected_order_id is None or self._selected_order is None:
            return
        dialog = ReceiptDialog(self._selected_order, self._medicine_names, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self._order_service.receive_order(self._context, self._selected_order_id, dialog.receipt())
            self._complete_change("Order received and stock batches created.", True)
        except (DomainError, OSError, sqlite3.Error) as error:
            self._report_error(error)

    def _complete_change(self, message: str, inventory_changed: bool = False) -> None:
        self.status_label.setText(message)
        self.refresh()
        self.orders_changed.emit(inventory_changed)

    def _report_error(self, error: Exception) -> None:
        self.status_label.clear()
        self.error_occurred.emit(str(error))

    @staticmethod
    def _money(pence: int) -> str:
        return f"£{pence / 100:,.2f}"
