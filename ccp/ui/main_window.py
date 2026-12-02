"""Main desktop shell and role-aware navigation."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ccp.security import UserContext
from ccp.domain import Permission
from ccp.services import InventoryService, OrderService
from ccp.ui.overview import OverviewPage
from ccp.ui.inventory import InventoryPage
from ccp.ui.orders import OrderPage
from ccp.ui.registry import ModuleRegistry


_STYLESHEET = """
QMainWindow { background: #f4f7f8; }
QDialog, QMessageBox { background: #f4f7f8; color: #17384b; }
QLabel { color: #17384b; }
QCheckBox { color: #17384b; spacing: 7px; }
#applicationHeader { background: #102f43; color: white; }
#brandLabel { color: white; font-size: 16px; font-weight: 700; }
#sessionLabel { color: #d9e7ee; }
#sidebar { background: #e7eff2; border-right: 1px solid #cbd8dd; }
QPushButton[nav="true"] { text-align: left; border: 0; padding: 10px 12px; color: #29434e; background: transparent; }
QPushButton[nav="true"]:hover { background: #d4e2e7; }
QPushButton[nav="true"]:checked { background: #008c82; color: white; font-weight: 600; }
QPushButton[nav="true"]:disabled { color: #8b9aa0; background: transparent; }
#pageTitle { font-size: 24px; font-weight: 700; color: #17384b; }
#pageSubtitle { color: #5c7079; }
#sectionTitle { font-size: 16px; font-weight: 700; color: #17384b; }
#metricCard { background: white; border: 1px solid #cfdbdf; border-radius: 6px; }
QLabel[class="metricValue"] { font-size: 27px; font-weight: 700; color: #008c82; }
QLabel[class="metricTitle"] { color: #5c7079; }
QTableWidget { background: white; color: #17384b; border: 1px solid #cfdbdf; gridline-color: #dbe4e7; }
QTableWidget::item { color: #17384b; padding: 4px; }
QHeaderView::section { background: #17384b; color: white; padding: 7px; border: 0; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit { background: white; color: #17384b; border: 1px solid #b8c9cf; border-radius: 3px; padding: 6px; }
QComboBox QAbstractItemView { background: white; color: #17384b; selection-background-color: #d4eae8; }
QPushButton { background: #008c82; color: white; border: 0; border-radius: 4px; padding: 8px 14px; }
QPushButton:hover { background: #00776f; }
QPushButton:disabled { background: #d7e0e3; color: #7b8b92; }
"""


class PendingPage(QWidget):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.setObjectName("pendingPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        message = QLabel(
            "This interface has not been implemented yet. "
            "The underlying module will be connected in a later UI increment."
        )
        message.setWordWrap(True)
        message.setObjectName("pendingMessage")
        layout.addWidget(heading)
        layout.addWidget(message)
        layout.addStretch()


class MainWindow(QMainWindow):
    def __init__(
        self,
        inventory_service: InventoryService,
        context: UserContext,
        registry: ModuleRegistry | None = None,
        order_service: OrderService | None = None,
    ) -> None:
        super().__init__()
        self.setObjectName("mainWindow")
        self.setFont(QFont("Segoe UI", 10))
        self.setWindowTitle("CCP | Pharmacy Management System")
        self.setMinimumSize(960, 640)
        self.resize(1180, 760)
        self._inventory_service = inventory_service
        self._context = context
        self._order_service = order_service
        self._registry = registry or self._default_registry()
        self._pages: dict[str, QWidget] = {}
        self._buttons: dict[str, QPushButton] = {}
        self._build_ui()
        self.navigate("overview")

    def _default_registry(self) -> ModuleRegistry:
        registry = ModuleRegistry()
        can_read_inventory = self._context.has(Permission.INVENTORY_READ)
        can_read_orders = self._context.has(Permission.ORDER_READ)
        registry.register(
            "overview",
            "Overview",
            lambda: OverviewPage(self._inventory_service, self._context),
        )
        registry.register(
            "inventory",
            "Inventory",
            (
                lambda: InventoryPage(self._inventory_service, self._context)
            )
            if can_read_inventory
            else None,
            enabled=can_read_inventory,
        )
        registry.register(
            "orders",
            "Supplier orders",
            (
                lambda: OrderPage(
                    self._order_service, self._inventory_service, self._context
                )
            )
            if can_read_orders and self._order_service is not None
            else (lambda: PendingPage("Supplier orders")) if can_read_orders else None,
            enabled=can_read_orders,
        )
        for key, label in (
            ("accounts", "Accounts (later)"),
            ("requests", "Requests (later)"),
            ("prescriptions", "Prescriptions (later)"),
            ("billing", "Billing (later)"),
            ("reports", "Reports (later)"),
            ("complaints", "Complaints (later)"),
        ):
            registry.register(key, label, None, enabled=False)
        return registry

    def _build_ui(self) -> None:
        self.setStyleSheet(_STYLESHEET)
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setObjectName("applicationHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 12, 18, 12)
        brand = QLabel("CCP  |  Pharmacy Management System")
        brand.setObjectName("brandLabel")
        session = QLabel(
            f"{self._role_label(self._context)}  |  Development session"
        )
        session.setObjectName("sessionLabel")
        header_layout.addWidget(brand)
        header_layout.addStretch()
        header_layout.addWidget(session)
        root.addWidget(header)

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(190)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 18, 12, 18)
        sidebar_layout.setSpacing(3)
        workspace = QLabel("WORKSPACE")
        workspace.setObjectName("workspaceLabel")
        sidebar_layout.addWidget(workspace)
        for definition in self._registry.definitions():
            button = QPushButton(definition.label)
            button.setObjectName(f"nav_{definition.key}")
            button.setProperty("nav", True)
            button.setCheckable(definition.enabled)
            button.setEnabled(definition.enabled)
            if definition.enabled:
                button.clicked.connect(
                    lambda checked=False, key=definition.key: self.navigate(key)
                )
            self._buttons[definition.key] = button
            sidebar_layout.addWidget(button)
        sidebar_layout.addStretch()
        content.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.stack.setObjectName("moduleStack")
        content.addWidget(self.stack, 1)
        root.addLayout(content, 1)
        self.setCentralWidget(central)

    def navigate(self, key: str) -> None:
        if key not in self._pages:
            page = self._registry.create(key)
            if isinstance(page, OverviewPage):
                page.error_occurred.connect(self.show_error)
            elif isinstance(page, InventoryPage):
                page.error_occurred.connect(self.show_error)
                page.inventory_changed.connect(self._refresh_overview)
            elif isinstance(page, OrderPage):
                page.error_occurred.connect(self.show_error)
                page.orders_changed.connect(self._order_changed)
            self._pages[key] = page
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(self._pages[key])
        for button_key, button in self._buttons.items():
            if button.isCheckable():
                button.setChecked(button_key == key)

        if isinstance(self.stack.currentWidget(), (OverviewPage, InventoryPage, OrderPage)):
            self.stack.currentWidget().refresh()

    def _refresh_overview(self) -> None:
        page = self._pages.get("overview")
        if isinstance(page, OverviewPage):
            page.refresh()

    def _order_changed(self, inventory_changed: bool) -> None:
        self._refresh_overview()
        if inventory_changed:
            page = self._pages.get("inventory")
            if isinstance(page, InventoryPage):
                page.refresh()

    def show_error(self, message: str) -> None:
        QMessageBox.critical(self, "CCP PMS error", message)

    @staticmethod
    def _role_label(context: UserContext) -> str:
        return context.role.value.replace("_", " ").title()

