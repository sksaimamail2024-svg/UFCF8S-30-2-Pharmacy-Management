from pathlib import Path

import pytest

from ccp.config import AppConfig


def test_default_database_path_is_inside_project(tmp_path: Path) -> None:
    config = AppConfig.load(tmp_path)

    assert config.database_path == tmp_path / "data" / "ccp_pms.db"
    assert config.expiry_warning_days == 30


def test_database_path_can_be_overridden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    configured = tmp_path / "custom.db"
    monkeypatch.setenv("CCP_DATABASE_PATH", str(configured))

    assert AppConfig.load(tmp_path).database_path == configured


def test_negative_expiry_warning_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="zero or greater"):
        AppConfig(tmp_path / "test.db", expiry_warning_days=-1)


def test_demo_mode_uses_separate_default_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CCP_DEMO_MODE", "true")
    monkeypatch.delenv("CCP_DATABASE_PATH", raising=False)

    config = AppConfig.load(tmp_path)

    assert config.demo_mode is True
    assert config.database_path == tmp_path / "data" / "ccp_pms_demo.db"


def test_invalid_demo_flag_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CCP_DEMO_MODE", "sometimes")

    with pytest.raises(ValueError, match="boolean flag"):
        AppConfig.load(tmp_path)


@pytest.mark.parametrize(
    ("arguments", "error_type"),
    [
        ({"database_path": "database.db"}, TypeError),
        ({"database_path": Path("database.db"), "expiry_warning_days": True}, TypeError),
        ({"database_path": Path("database.db"), "expiry_warning_days": 2.5}, TypeError),
        ({"database_path": Path("database.db"), "demo_mode": "false"}, TypeError),
    ],
)
def test_direct_configuration_rejects_invalid_types(
    arguments: dict[str, object], error_type: type[Exception]
) -> None:
    with pytest.raises(error_type):
        AppConfig(**arguments)  # type: ignore[arg-type]



