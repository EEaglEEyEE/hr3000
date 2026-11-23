"""Migration 0167 (Gutschrift je Abwesenheitstag): upgrade() legt absences.credit_manual (Standard aus) und
absence_credit_days an, downgrade() entfernt beides – gegen ein minimales Schema in SQLite."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _VERSIONS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m0167 = _load("0167_flexible_monthly_credit")


@pytest.fixture
def conn():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text("PRAGMA foreign_keys=ON"))
        connection.execute(
            sa.text("CREATE TABLE absences (id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL, date_from DATE, date_to DATE)")
        )
        connection.execute(sa.text("INSERT INTO absences VALUES (1, 7, '2026-11-02', '2026-11-06')"))
        yield connection
    engine.dispose()


def _run(conn, step) -> None:
    with Operations.context(MigrationContext.configure(conn)):
        step()


def _columns(conn, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def test_chain() -> None:
    assert (m0167.revision, m0167.down_revision) == ("0167_flexible_monthly_credit", "0166_employee_time_tracking")


def test_upgrade_keeps_existing_absences_automatic(conn) -> None:
    _run(conn, m0167.upgrade)
    assert "credit_manual" in _columns(conn, "absences")
    assert conn.execute(sa.text("SELECT credit_manual FROM absences")).scalar_one() in (0, False)
    conn.execute(sa.text("INSERT INTO absence_credit_days (absence_id, date, minutes) VALUES (1, '2026-11-02', 240)"))
    # eindeutig je Abwesenheit und Tag
    with pytest.raises(sa.exc.IntegrityError):
        conn.execute(sa.text("INSERT INTO absence_credit_days (absence_id, date, minutes) VALUES (1, '2026-11-02', 60)"))
    # nur zu bestehenden Abwesenheiten
    with pytest.raises(sa.exc.IntegrityError):
        conn.execute(sa.text("INSERT INTO absence_credit_days (absence_id, date, minutes) VALUES (99, '2026-11-02', 60)"))


def test_upgrade_is_idempotent_and_downgrade_removes(conn) -> None:
    _run(conn, m0167.upgrade)
    _run(conn, m0167.upgrade)  # zweiter Lauf ändert nichts
    _run(conn, m0167.downgrade)
    assert "credit_manual" not in _columns(conn, "absences")
    assert not sa.inspect(conn).has_table("absence_credit_days")
    assert conn.execute(sa.text("SELECT count(*) FROM absences")).scalar_one() == 1


def test_enum_helpers() -> None:
    assert m0167.parse_enum_values("enum('LOGIN','ROLE_CHANGED')") == ["LOGIN", "ROLE_CHANGED"]
    assert m0167.merged_values(["LOGIN"], ("ABSENCE_CREDIT_CHANGED",)) == ["LOGIN", "ABSENCE_CREDIT_CHANGED"]
    assert m0167.merged_values(["ABSENCE_CREDIT_CHANGED"], ("ABSENCE_CREDIT_CHANGED",)) == ["ABSENCE_CREDIT_CHANGED"]
