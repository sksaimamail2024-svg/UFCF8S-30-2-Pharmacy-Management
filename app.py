"""Command-line bootstrap for the desktop application foundation."""

from __future__ import annotations

import argparse
from pathlib import Path
import sqlite3
import sys

from ccp.bootstrap import bootstrap_application
from ccp.config import AppConfig
from ccp.domain import DomainError
from ccp.domain import Role
from ccp.ui import run_desktop


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Initialize the CCP PMS foundation")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="use fictional demo data and temporary development sessions",
    )
    parser.add_argument("--database", type=Path, help="override the SQLite path")
    parser.add_argument(
        "--initialize-only",
        action="store_true",
        help="initialize the database without opening the desktop window",
    )
    return parser.parse_args()


def main() -> int:
    arguments = _arguments()
    try:
        project_root = Path(__file__).resolve().parent
        database_path = arguments.database
        if database_path is None:
            filename = "ccp_pms_demo.db" if arguments.demo else "ccp_pms.db"
            database_path = project_root / "data" / filename
        config = AppConfig(
            database_path=database_path.expanduser().resolve(),
            demo_mode=arguments.demo,
        )
        container = bootstrap_application(config)
        mode = "demo" if config.demo_mode else "normal"
        if config.demo_mode and not arguments.initialize_only:
            context = container.development_sessions.context_for(  # type: ignore[union-attr]
                Role.STOCK_MANAGER
            )
            exit_code = run_desktop(container, context)
            if exit_code != 0:
                return exit_code
        print(f"CCP PMS foundation initialized in {mode} mode.")
        print(f"Database: {container.config.database_path}")
        if not config.demo_mode:
            print(
                "Desktop GUI requires Account module authentication; "
                "use --demo for the temporary development session."
            )
        return 0
    except (
        DomainError,
        OSError,
        RuntimeError,
        sqlite3.Error,
        TypeError,
        ValueError,
    ) as error:
        print(f"CCP PMS startup failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

