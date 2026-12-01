"""Explicit, fictional development fixtures for a designated demo database."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
import json

from ccp.config import AppConfig
from ccp.db import UnitOfWork, apply_migrations, connect_database
from ccp.db.time import Clock, to_utc_text, utc_now
from ccp.domain import Role, ValidationError
from ccp.security import UserContext


DEMO_FIXTURE_NAME = "ccp_demo_v1"
DateProvider = Callable[[], date]

_DEMO_USERNAMES: dict[Role, str] = {
    Role.MEDICINE_COUNTER_ASSISTANT: "demo.counter",
    Role.STOCK_MANAGER: "demo.stock_manager",
    Role.FINANCE_MANAGER: "demo.finance_manager",
    Role.LEAD_PHARMACIST: "demo.lead_pharmacist",
    Role.SYSTEM_MANAGER: "demo.system_manager",
}

_BUSINESS_TABLES = (
    "users",
    "suppliers",
    "medicines",
    "stock_batches",
    "supplier_orders",
    "order_lines",
    "stock_movements",
    "audit_log",
)


def load_demo_fixtures(
    config: AppConfig,
    clock: Clock = utc_now,
    date_provider: DateProvider = date.today,
) -> bool:
    """Load fictional records once; return False when already loaded."""

    validate_demo_destination(config)
    setup = connect_database(config.database_path)
    try:
        apply_migrations(setup)
    finally:
        setup.close()
    connection_factory = lambda: connect_database(config.database_path)
    with UnitOfWork(connection_factory) as unit_of_work:
        connection = unit_of_work.connection
        already_loaded = connection.execute(
            "SELECT 1 FROM fixture_loads WHERE name = ?",
            (DEMO_FIXTURE_NAME,),
        ).fetchone()
        if already_loaded is not None:
            unit_of_work.commit()
            return False
        nonempty = [
            table
            for table in _BUSINESS_TABLES
            if connection.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
            is not None
        ]
        if nonempty:
            raise ValidationError(
                "demo fixtures require an empty business database; found data in "
                + ", ".join(nonempty)
            )
        timestamp = to_utc_text(clock())
        today = date_provider()
        if type(today) is not date:
            raise ValidationError("demo date provider must return a date")

        user_ids = _insert_users(connection)
        supplier_ids = _insert_suppliers(connection)
        medicine_ids = _insert_medicines(connection)
        _insert_batches_and_movements(
            connection,
            medicine_ids,
            user_ids[Role.STOCK_MANAGER],
            today,
            timestamp,
        )
        _insert_orders(
            connection,
            supplier_ids,
            medicine_ids,
            user_ids[Role.STOCK_MANAGER],
            timestamp,
        )
        connection.execute(
            """
            INSERT INTO audit_log(
                actor_id, action, target_type, target_id, occurred_at, detail
            ) VALUES (?, 'DEMO_FIXTURES_LOADED', 'database_fixture', 1, ?, ?)
            """,
            (
                user_ids[Role.SYSTEM_MANAGER],
                timestamp,
                json.dumps(
                    {"fixture": DEMO_FIXTURE_NAME},
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            ),
        )
        connection.execute(
            "INSERT INTO fixture_loads(name, loaded_at) VALUES (?, ?)",
            (DEMO_FIXTURE_NAME, timestamp),
        )
        unit_of_work.commit()
    return True


def validate_demo_destination(config: AppConfig) -> None:
    if not config.demo_mode:
        raise ValidationError("demo fixtures require explicit demo mode")
    if "demo" not in config.database_path.stem.lower():
        raise ValidationError("demo database filename must contain 'demo'")


def _insert_users(connection) -> dict[Role, int]:
    result: dict[Role, int] = {}
    for role, username in _DEMO_USERNAMES.items():
        result[role] = int(
            connection.execute(
                "INSERT INTO users(username, role) VALUES (?, ?) RETURNING id",
                (username, role.value),
            ).fetchone()[0]
        )
    return result


def _insert_suppliers(connection) -> list[int]:
    return [
        int(
            connection.execute(
                "INSERT INTO suppliers(name, contact) VALUES (?, ?) RETURNING id",
                (name, contact),
            ).fetchone()[0]
        )
        for name, contact in (
            ("Demo Supplier One", "orders@example.invalid"),
            ("Demo Supplier Two", "supply@example.invalid"),
        )
    ]


def _insert_medicines(connection) -> dict[str, int]:
    result: dict[str, int] = {}
    for key, name, dosage, purpose, reorder_level in (
        ("in", "Demo In Stock", "10 mg", "Fictional demonstration medicine", 10),
        ("low", "Demo Low Stock", "20 mg", "Fictional demonstration medicine", 10),
        ("out", "Demo Out of Stock", "5 mg", "Fictional demonstration medicine", 5),
        ("near", "Demo Near Expiry", "25 mg", "Fictional demonstration medicine", 5),
        ("expired", "Demo Expired Stock", "50 mg", "Fictional demonstration medicine", 5),
    ):
        result[key] = int(
            connection.execute(
                """
                INSERT INTO medicines(
                    name, dosage, purpose, restricted, reorder_level
                ) VALUES (?, ?, ?, 0, ?) RETURNING id
                """,
                (name, dosage, purpose, reorder_level),
            ).fetchone()[0]
        )
    return result


def _insert_batches_and_movements(
    connection,
    medicine_ids: dict[str, int],
    actor_id: int,
    today: date,
    timestamp: str,
) -> None:
    for key, lot, expiry, quantity in (
        ("in", "DEMO-IN-001", today + timedelta(days=180), 25),
        ("low", "DEMO-LOW-001", today + timedelta(days=120), 4),
        ("near", "DEMO-NEAR-001", today + timedelta(days=12), 12),
        ("expired", "DEMO-EXP-001", today - timedelta(days=5), 7),
    ):
        batch_id = int(
            connection.execute(
                """
                INSERT INTO stock_batches(
                    medicine_id, lot, expiry_date, quantity
                ) VALUES (?, ?, ?, ?) RETURNING id
                """,
                (medicine_ids[key], lot, expiry.isoformat(), quantity),
            ).fetchone()[0]
        )
        connection.execute(
            """
            INSERT INTO stock_movements(
                batch_id, actor_id, delta, reason, occurred_at
            ) VALUES (?, ?, ?, 'Demo fixture opening balance', ?)
            """,
            (batch_id, actor_id, quantity, timestamp),
        )


def _insert_orders(
    connection,
    supplier_ids: list[int],
    medicine_ids: dict[str, int],
    actor_id: int,
    timestamp: str,
) -> None:
    for supplier_id, status, medicine_id, quantity, cost in (
        (supplier_ids[0], "PLACED", medicine_ids["out"], 20, 125),
        (supplier_ids[1], "PROCESSING", medicine_ids["low"], 30, 210),
        (supplier_ids[0], "DISPATCHED", medicine_ids["in"], 15, 175),
    ):
        order_id = int(
            connection.execute(
                """
                INSERT INTO supplier_orders(
                    supplier_id, created_by, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?) RETURNING id
                """,
                (supplier_id, actor_id, status, timestamp, timestamp),
            ).fetchone()[0]
        )
        connection.execute(
            """
            INSERT INTO order_lines(
                order_id, medicine_id, quantity, unit_cost_pence
            ) VALUES (?, ?, ?, ?)
            """,
            (order_id, medicine_id, quantity, cost),
        )


class DevelopmentSessionProvider:
    """Temporary role fixtures available only for an explicit demo database."""

    def __init__(self, config: AppConfig) -> None:
        validate_demo_destination(config)
        self._config = config

    def context_for(self, role: Role) -> UserContext:
        if not isinstance(role, Role):
            raise ValidationError("demo session role is invalid")
        connection = connect_database(self._config.database_path)
        try:
            row = connection.execute(
                "SELECT id, active FROM users WHERE username = ? AND role = ?",
                (_DEMO_USERNAMES[role], role.value),
            ).fetchone()
        finally:
            connection.close()
        if row is None or not bool(row["active"]):
            raise ValidationError("active demo user was not found")
        return UserContext(user_id=int(row["id"]), role=role)

