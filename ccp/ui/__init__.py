"""PySide6 desktop shell, pages, and navigation."""

from ccp.ui.application import run_desktop
from ccp.ui.main_window import MainWindow
from ccp.ui.inventory import InventoryPage
from ccp.ui.overview import OverviewPage
from ccp.ui.orders import OrderEntryDialog, OrderPage, ReceiptDialog
from ccp.ui.registry import ModuleRegistry

__all__ = [
    "InventoryPage",
    "MainWindow",
    "ModuleRegistry",
    "OverviewPage",
    "OrderEntryDialog",
    "OrderPage",
    "ReceiptDialog",
    "run_desktop",
]

