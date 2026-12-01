"""Gesichtsprüfung am Tablet (freiwillig je Mitarbeiter, biometrisch).

- employee_face_templates: verschlüsselter Merkmalsvektor je Mitarbeiter (nie ein Bild), mit Modellkennung und
  Fassung der Einwilligung; wird mit dem Mitarbeiter gelöscht.
- app_settings.kiosk_face_enabled (Standard aus) und kiosk_face_threshold_percent (Standard 55).
- audit_log_entries.action: EMPLOYEE_FACE_REGISTERED, EMPLOYEE_FACE_REMOVED, EMPLOYEE_FACE_FALLBACK (nur MySQL
  kennt echte Enums; angehängt an die Liste, die gerade in der Datenbank steht – wie 0167).

Revision ID: 0168_face_verification
Revises: 0167_flexible_monthly_credit
Create Date: 2026-12-01

"""
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0168_face_verification"
down_revision: Union[str, None] = "0167_flexible_monthly_credit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_AUDIT_VALUES = ("EMPLOYEE_FACE_REGISTERED", "EMPLOYEE_FACE_REMOVED", "EMPLOYEE_FACE_FALLBACK")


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
    if not sa.inspect(conn).has_table("employee_face_templates"):
        op.create_table(
            "employee_face_templates",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("template_encrypted", sa.Text(), nullable=False),
            sa.Column("dimensions", sa.Integer(), nullable=False),
            sa.Column("model_id", sa.String(50), nullable=False),
            sa.Column("consent_version", sa.Integer(), nullable=False),
            sa.Column("consent_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("registered_device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="SET NULL"), nullable=True),
        )
    columns = _columns(conn, "app_settings")
    if "kiosk_face_enabled" not in columns:
        op.add_column("app_settings", sa.Column("kiosk_face_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "kiosk_face_threshold_percent" not in columns:
        op.add_column("app_settings", sa.Column("kiosk_face_threshold_percent", sa.Integer(), nullable=False, server_default="55"))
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
            op.execute(
                "DELETE FROM `audit_log_entries` WHERE `action` IN "
                "('EMPLOYEE_FACE_REGISTERED', 'EMPLOYEE_FACE_REMOVED', 'EMPLOYEE_FACE_FALLBACK')"
            )
            op.alter_column(
                "audit_log_entries", "action", existing_type=sa.Enum(*current, name="auditaction"),
                type_=sa.Enum(*target, name="auditaction"), existing_nullable=False,
            )
    columns = _columns(conn, "app_settings")
    with op.batch_alter_table("app_settings") as batch:
        if "kiosk_face_threshold_percent" in columns:
            batch.drop_column("kiosk_face_threshold_percent")
        if "kiosk_face_enabled" in columns:
            batch.drop_column("kiosk_face_enabled")
    if sa.inspect(conn).has_table("employee_face_templates"):
        op.drop_table("employee_face_templates")
