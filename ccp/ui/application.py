"""Qt application runner for the composed desktop shell."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from ccp.bootstrap import ApplicationContainer
from ccp.security import UserContext
from ccp.ui.main_window import MainWindow


def run_desktop(
    container: ApplicationContainer, context: UserContext
) -> int:
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName("CCP Pharmacy Management System")
    window = MainWindow(
        container.inventory_service,
        context,
        order_service=container.order_service,
    )
    window.show()
    return application.exec()

