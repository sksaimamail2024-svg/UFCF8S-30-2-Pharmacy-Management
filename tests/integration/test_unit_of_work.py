from pathlib import Path

from ccp.db import UnitOfWork, apply_migrations, connect_database


def _factory(path: Path):
    return lambda: connect_database(path)


def test_uncommitted_unit_of_work_rolls_back(tmp_path: Path) -> None:
    path = tmp_path / "uow.db"
    setup = connect_database(path)
    apply_migrations(setup)
    setup.close()

    with UnitOfWork(_factory(path)) as unit_of_work:
        unit_of_work.connection.execute(
            "INSERT INTO users(username, role) VALUES ('rollback.user', 'STOCK_MANAGER')"
        )

    check = connect_database(path)
    count = check.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    check.close()

    assert count == 0


def test_committed_unit_of_work_persists(tmp_path: Path) -> None:
    path = tmp_path / "uow.db"
    setup = connect_database(path)
    apply_migrations(setup)
    setup.close()

    with UnitOfWork(_factory(path)) as unit_of_work:
        unit_of_work.connection.execute(
            "INSERT INTO users(username, role) VALUES ('commit.user', 'STOCK_MANAGER')"
        )
        unit_of_work.commit()

    check = connect_database(path)
    count = check.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    check.close()

    assert count == 1


def test_exception_rolls_back_unit_of_work(tmp_path: Path) -> None:
    path = tmp_path / "uow.db"
    setup = connect_database(path)
    apply_migrations(setup)
    setup.close()

    try:
        with UnitOfWork(_factory(path)) as unit_of_work:
            unit_of_work.connection.execute(
                "INSERT INTO users(username, role) VALUES ('error.user', 'STOCK_MANAGER')"
            )
            raise RuntimeError("forced failure")
    except RuntimeError:
        pass

    check = connect_database(path)
    count = check.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    check.close()

    assert count == 0

