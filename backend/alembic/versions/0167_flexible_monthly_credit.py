"""Flexibles Modell mit festen Monatsstunden und Gutschrift je Abwesenheitstag.

- absences.credit_manual: HR legt die Gutschrift einer Abwesenheit je Tag selbst fest (flexible Modelle).
- absence_credit_days: Gutschrift je Abwesenheit und Tag (Minuten), eindeutig je Abwesenheit und Datum,
  wird mit der Abwesenheit gelöscht.
- audit_log_entries.action: neuer Wert ABSENCE_CREDIT_CHANGED (nur MySQL kennt echte Enums; angehängt an
  die Liste, die gerade in der Datenbank steht – wie 0157).

Das flexible Monatssoll selbst braucht keine Schemaänderung: es steht wie das feste Monatssoll in
target_minutes/target_period (MONTHLY) der Fassung bzw. Modell-Fassung. Bestehende Abwesenheiten behalten die
automatische Gutschrift (server_default false).

Revision ID: 0167_flexible_monthly_credit
Revises: 0166_employee_time_tracking
Create Date: 2026-11-23

"""
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0167_flexible_monthly_credit"
down_revision: Union[str, None] = "0166_employee_time_tracking"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_AUDIT_VALUES = ("ABSENCE_CREDIT_CHANGED",)


def parse_enum_values(column_type: str) -> list[str]:
    """Werte aus der MySQL-Typangabe ``enum('A','B')``."""
    return re.findall(r"'((?:[^']|'')*)'", column_type)


def merged_values(current: list[str], added: Sequence[str]) -> list[str]:
    return current + [value for value in added if value not in current]


def _current_values(conn) -> list[str]:
    row = conn.execute(
        sa.text(
            "SELECT COLUMN_TYPE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'audit_log_entries' AND COLUMN_NAME = 'action'"
        )
    ).first()
    return parse_enum_values(row[0]) if row else []


def _columns(conn, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()
    if "credit_manual" not in _columns(conn, "absences"):
        op.add_column("absences", sa.Column("credit_manual", sa.Boolean(), nullable=False, server_default=sa.false()))
    if not sa.inspect(conn).has_table("absence_credit_days"):
        op.create_table(
            "absence_credit_days",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("absence_id", sa.Integer(), sa.ForeignKey("absences.id", ondelete="CASCADE"), nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("minutes", sa.Integer(), nullable=False),
            sa.UniqueConstraint("absence_id", "date", name="uq_absence_credit_day"),
        )
        op.create_index("ix_absence_credit_days_absence_id", "absence_credit_days", ["absence_id"])
    if conn.dialect.name != "mysql":
        return
    current = _current_values(conn)
    target = merged_values(current, _AUDIT_VALUES)
    if current and target != current:
        op.alter_column(
            "audit_log_entries", "action", existing_type=sa.Enum(*current, name="auditaction"),
            type_=sa.Enum(*target, name="auditaction"), existing_nullable=False,
        )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == "mysql":
        current = _current_values(conn)
        target = [value for value in current if value not in _AUDIT_VALUES]
        if current and target != current:
            op.execute("DELETE FROM `audit_log_entries` WHERE `action` = 'ABSENCE_CREDIT_CHANGED'")
            op.alter_column(
                "audit_log_entries", "action", existing_type=sa.Enum(*current, name="auditaction"),
                type_=sa.Enum(*target, name="auditaction"), existing_nullable=False,
            )
    if sa.inspect(conn).has_table("absence_credit_days"):
        op.drop_index("ix_absence_credit_days_absence_id", table_name="absence_credit_days")
        op.drop_table("absence_credit_days")
    if "credit_manual" in _columns(conn, "absences"):
        with op.batch_alter_table("absences") as batch:
            batch.drop_column("credit_manual")
