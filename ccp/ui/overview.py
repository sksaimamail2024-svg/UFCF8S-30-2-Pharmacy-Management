"""Stock overview backed by the authorized inventory service."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ccp.domain import DomainError, StockRow, StockStatus
from ccp.security import UserContext
from ccp.services import InventoryService


class MetricCard(QFrame):
    def __init__(self, title: str, object_name: str) -> None:
        super().__init__()
        self.setObjectName("metricCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        self.value_label = QLabel("0")
        self.value_label.setObjectName(object_name)
        self.value_label.setProperty("class", "metricValue")
        title_label = QLabel(title)
        title_label.setProperty("class", "metricTitle")
        layout.addWidget(self.value_label)
        layout.addWidget(title_label)

    def set_value(self, value: int) -> None:
        self.value_label.setText(str(value))


class OverviewPage(QWidget):
    error_occurred = Signal(str)

    def __init__(
        self, inventory_service: InventoryService, context: UserContext
    ) -> None:
        super().__init__()
        self.setObjectName("overviewPage")
        self._inventory_service = inventory_service
        self._context = context
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        heading_row = QHBoxLayout()
        headings = QVBoxLayout()
        title = QLabel("Stock overview")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Monitor stock and expiry exceptions before ordering.")
        subtitle.setObjectName("pageSubtitle")
        headings.addWidget(title)
        headings.addWidget(subtitle)
        heading_row.addLayout(headings)
        heading_row.addStretch()
        refresh_button = QPushButton("Refresh")
        refresh_button.setObjectName("refreshOverviewButton")
        refresh_button.clicked.connect(self.refresh)
        heading_row.addWidget(refresh_button)
        layout.addLayout(heading_row)

        cards = QGridLayout()
        cards.setSpacing(12)
        self.active_card = MetricCard("Active medicines", "activeMedicineCount")
        self.low_card = MetricCard("Low stock", "lowStockCount")
        self.out_card = MetricCard("Out of stock", "outOfStockCount")
        self.expiry_card = MetricCard("Near expiry", "nearExpiryCount")
        cards.addWidget(self.active_card, 0, 0)
        cards.addWidget(self.low_card, 0, 1)
        cards.addWidget(self.out_card, 0, 2)
        cards.addWidget(self.expiry_card, 0, 3)
        layout.addLayout(cards)

        section_label = QLabel("Priority alerts")
        section_label.setObjectName("sectionTitle")
        layout.addWidget(section_label)

        self.alert_table = QTableWidget(0, 4)
        self.alert_table.setObjectName("priorityAlertTable")
        self.alert_table.setHorizontalHeaderLabels(
            ["Medicine", "Usable", "Issue", "Next expiry"]
        )
        self.alert_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.alert_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.alert_table.setAlternatingRowColors(True)
        self.alert_table.verticalHeader().setVisible(False)
        header = self.alert_table.horizontalHeader()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.alert_table, 1)

        self.empty_label = QLabel("No priority stock alerts.")
        self.empty_label.setObjectName("emptyAlertLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_label)

    def refresh(self) -> None:
        try:
            rows = self._inventory_service.list_stock(self._context)
            self._render(rows)
        except (DomainError, OSError, sqlite3.Error) as error:
            self.error_occurred.emit(str(error))

    def _render(self, rows: list[StockRow]) -> None:
        self.active_card.set_value(len(rows))
        self.low_card.set_value(
            sum(row.status is StockStatus.LOW for row in rows)
        )
        self.out_card.set_value(
            sum(row.status is StockStatus.OUT for row in rows)
        )
        self.expiry_card.set_value(
            sum(row.expiring_batch_count > 0 for row in rows)
        )

        alerts = [row for row in rows if self._issues(row)]
        self.alert_table.setRowCount(len(alerts))
        for table_row, stock_row in enumerate(alerts):
            values = (
                f"{stock_row.medicine_name} / {stock_row.dosage}",
                str(stock_row.usable_quantity),
                "; ".join(self._issues(stock_row)),
                stock_row.next_expiry.isoformat()
                if stock_row.next_expiry is not None
                else "-",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.alert_table.setItem(table_row, column, item)
        has_alerts = bool(alerts)
        self.alert_table.setVisible(has_alerts)
        self.empty_label.setVisible(not has_alerts)

    @staticmethod
    def _issues(row: StockRow) -> list[str]:
        issues: list[str] = []
        if row.status is StockStatus.OUT:
            issues.append("OUT OF STOCK")
        elif row.status is StockStatus.LOW:
            issues.append("LOW STOCK")
        if row.expiring_batch_count > 0:
            issues.append(f"{row.expiring_batch_count} NEAR EXPIRY")
        if row.expired_batch_count > 0:
            issues.append(f"{row.expired_batch_count} EXPIRED BATCH")
        return issues

