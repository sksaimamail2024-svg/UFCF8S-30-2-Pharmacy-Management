"""Runtime configuration for the desktop application."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Values needed to start the local desktop application."""

    database_path: Path
    expiry_warning_days: int = 30
    demo_mode: bool = False

    @classmethod
    def load(cls, project_root: Path | None = None) -> "AppConfig":
        """Load configuration, allowing a local database-path override."""

        root = (project_root or Path.cwd()).resolve()
        demo_mode = _environment_flag("CCP_DEMO_MODE")
        configured_path = os.getenv("CCP_DATABASE_PATH")
        database_path = (
            Path(configured_path).expanduser().resolve()
            if configured_path
            else root
            / "data"
            / ("ccp_pms_demo.db" if demo_mode else "ccp_pms.db")
        )
        return cls(database_path=database_path, demo_mode=demo_mode)

    def __post_init__(self) -> None:
        if not isinstance(self.database_path, Path):
            raise TypeError("database_path must be a Path")
        if isinstance(self.expiry_warning_days, bool) or not isinstance(
            self.expiry_warning_days, int
        ):
            raise TypeError("expiry_warning_days must be an integer")
        if self.expiry_warning_days < 0:
            raise ValueError("expiry_warning_days must be zero or greater")
        if not isinstance(self.demo_mode, bool):
            raise TypeError("demo_mode must be true or false")


def _environment_flag(name: str) -> bool:
    value = os.getenv(name, "").strip().lower()
    if value in {"", "0", "false", "no", "off"}:
        return False
    if value in {"1", "true", "yes", "on"}:
        return True
    raise ValueError(f"{name} must be a boolean flag")


