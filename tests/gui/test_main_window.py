from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QWidget,
)

from ccp.bootstrap import bootstrap_application
from ccp.config import AppConfig
from ccp.domain import Medicine, Role, StockRow, StockStatus, ValidationError
from ccp.security import UserContext
from ccp.ui.main_window import MainWindow, PendingPage
from ccp.ui.inventory import InventoryPage
from ccp.ui.overview import OverviewPage
from ccp.ui.orders import OrderPage
from ccp.ui.registry import ModuleRegistry


class FakeInventoryService:
    def __init__(self) -> None:
        self.rows = [
            StockRow(
                1,
                0,
                StockStatus.OUT,
                None,
                expired_batch_count=1,
                medicine_name="Demo Out",
                dosage="5 mg",
            ),
            StockRow(
                2,
                4,
                StockStatus.LOW,
                date(2027, 4, 10),
                expiring_batch_count=1,
                medicine_name="Demo Low",
                dosage="10 mg",
            ),
            StockRow(
                3,
                25,
                StockStatus.IN_STOCK,
                date(2027, 8, 1),
                medicine_name="Demo In",
                dosage="20 mg",
            ),
        ]
        self.medicines = {
            1: Medicine("Demo Out", "5 mg", "Demo", 5, id=1),
            2: Medicine("Demo Low", "10 mg", "Demo", 10, id=2),
            3: Medicine("Demo In", "20 mg", "Demo", 10, id=3),
        }
        self.failure: Exception | None = None

    def list_stock(self, context, query=None):
        if self.failure is not None:
            raise self.failure
        return list(self.rows)

    def get_medicine(self, context, medicine_id):
        return self.medicines[medicine_id]


@pytest.fixture
def context() -> UserContext:
    return UserContext(1, Role.STOCK_MANAGER)


def test_overview_renders_metrics_and_priority_alerts(qtbot, context) -> None:
    page = OverviewPage(FakeInventoryService(), context)  # type: ignore[arg-type]
    qtbot.addWidget(page)
    page.show()
    page.refresh()

    assert page.findChild(QLabel, "activeMedicineCount").text() == "3"
    assert page.findChild(QLabel, "lowStockCount").text() == "1"
    assert page.findChild(QLabel, "outOfStockCount").text() == "1"
    assert page.findChild(QLabel, "nearExpiryCount").text() == "1"
    table = page.findChild(QTableWidget, "priorityAlertTable")
    assert table.rowCount() == 2
    issues = {table.item(row, 2).text() for row in range(table.rowCount())}
    assert any("OUT OF STOCK" in issue and "EXPIRED BATCH" in issue for issue in issues)
    assert any("LOW STOCK" in issue and "NEAR EXPIRY" in issue for issue in issues)


def test_overview_refresh_updates_visible_data(qtbot, context) -> None:
    service = FakeInventoryService()
    page = OverviewPage(service, context)  # type: ignore[arg-type]
    qtbot.addWidget(page)
    page.show()
    service.rows = []

    qtbot.mouseClick(
        page.findChild(QPushButton, "refreshOverviewButton"),
        Qt.MouseButton.LeftButton,
    )

    assert page.findChild(QLabel, "activeMedicineCount").text() == "0"
    assert not page.findChild(QTableWidget, "priorityAlertTable").isVisible()
    assert page.findChild(QLabel, "emptyAlertLabel").isVisible()


def test_overview_emits_controlled_service_error(qtbot, context) -> None:
    service = FakeInventoryService()
    page = OverviewPage(service, context)  # type: ignore[arg-type]
    qtbot.addWidget(page)
    service.failure = ValidationError("controlled failure")

    with qtbot.waitSignal(page.error_occurred, timeout=1000) as signal:
        page.refresh()

    assert signal.args == ["controlled failure"]


def test_main_window_navigation_marks_unfinished_and_future_modules(
    qtbot, context
) -> None:
    window = MainWindow(FakeInventoryService(), context)  # type: ignore[arg-type]
    qtbot.addWidget(window)
    window.show()

    overview = window.findChild(QPushButton, "nav_overview")
    inventory = window.findChild(QPushButton, "nav_inventory")
    accounts = window.findChild(QPushButton, "nav_accounts")
    assert overview.isChecked()
    assert inventory.isEnabled()
    assert not accounts.isEnabled()

    qtbot.mouseClick(inventory, Qt.MouseButton.LeftButton)

    assert inventory.isChecked()
    assert isinstance(window.stack.currentWidget(), InventoryPage)

    orders = window.findChild(QPushButton, "nav_orders")
    qtbot.mouseClick(orders, Qt.MouseButton.LeftButton)
    assert isinstance(window.stack.currentWidget(), PendingPage)
    message = window.stack.currentWidget().findChild(QLabel, "pendingMessage")
    assert "not been implemented" in message.text()


def test_main_window_has_readable_minimum_size_and_role(qtbot, context) -> None:
    window = MainWindow(FakeInventoryService(), context)  # type: ignore[arg-type]
    qtbot.addWidget(window)
    window.show()

    assert window.minimumWidth() >= 960
    assert window.minimumHeight() >= 640
    assert "Stock Manager" in window.findChild(QLabel, "sessionLabel").text()


def test_initial_overview_failure_reaches_window_error_handler(
    qtbot, context, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = FakeInventoryService()
    service.failure = ValidationError("initial load failed")
    captured: list[tuple[str, str]] = []
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda parent, title, message: captured.append((title, message)),
    )

    window = MainWindow(service, context)  # type: ignore[arg-type]
    qtbot.addWidget(window)

    assert captured == [("CCP PMS error", "initial load failed")]


@pytest.mark.parametrize(
    ("role", "orders_enabled"),
    [
        (Role.STOCK_MANAGER, True),
        (Role.FINANCE_MANAGER, True),
        (Role.SYSTEM_MANAGER, True),
        (Role.MEDICINE_COUNTER_ASSISTANT, False),
        (Role.LEAD_PHARMACIST, False),
    ],
)
def test_navigation_respects_role_permissions(
    qtbot, role: Role, orders_enabled: bool
) -> None:
    window = MainWindow(
        FakeInventoryService(), UserContext(1, role)  # type: ignore[arg-type]
    )
    qtbot.addWidget(window)

    assert window.findChild(QPushButton, "nav_inventory").isEnabled()
    assert (
        window.findChild(QPushButton, "nav_orders").isEnabled()
        is orders_enabled
    )


def test_module_registry_validates_and_lazily_creates_pages(qtbot) -> None:
    registry = ModuleRegistry()
    created: list[str] = []
    registry.register(
        "sample",
        "Sample",
        lambda: (created.append("sample") or QWidget()),
    )

    assert created == []
    page = registry.create("sample")
    qtbot.addWidget(page)
    assert created == ["sample"]
    with pytest.raises(ValueError, match="already registered"):
        registry.register("sample", "Duplicate", QWidget)
    with pytest.raises(ValueError, match="require a page factory"):
        registry.register("missing", "Missing", None)


def test_real_demo_composition_populates_overview(qtbot, tmp_path: Path) -> None:
    now = datetime(2027, 3, 1, 8, 0, tzinfo=timezone.utc)
    config = AppConfig(tmp_path / "desktop_demo.db", demo_mode=True)
    container = bootstrap_application(
        config,
        clock=lambda: now,
        date_provider=lambda: date(2027, 3, 1),
    )
    context = container.development_sessions.context_for(Role.STOCK_MANAGER)  # type: ignore[union-attr]
    window = MainWindow(
        container.inventory_service,
        context,
        order_service=container.order_service,
    )
    qtbot.addWidget(window)
    window.show()

    assert window.findChild(QLabel, "activeMedicineCount").text() == "5"
    assert window.findChild(QLabel, "lowStockCount").text() == "1"
    assert window.findChild(QLabel, "outOfStockCount").text() == "2"
    assert window.findChild(QLabel, "nearExpiryCount").text() == "1"
    qtbot.mouseClick(
        window.findChild(QPushButton, "nav_orders"), Qt.MouseButton.LeftButton
    )
    assert isinstance(window.stack.currentWidget(), OrderPage)
    assert window.findChild(QTableWidget, "orderTable").rowCount() == 3

