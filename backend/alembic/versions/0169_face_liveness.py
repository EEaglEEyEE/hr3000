"""Lebenderkennung der Gesichtsprüfung einstellbar (app_settings.kiosk_face_liveness).

BLINK (Standard) = einmal blinzeln, BLINK_OR_TURN = blinzeln oder Kopf drehen (zufällig), OFF = keine Lebenderkennung
(Fotos würden dann genügen). Bestehende Firmen bekommen BLINK; die Gesichtsprüfung selbst ist weiter standardmäßig aus.

Revision ID: 0169_face_liveness
Revises: 0168_face_verification
Create Date: 2026-12-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0169_face_liveness"
down_revision: Union[str, None] = "0168_face_verification"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(conn, table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()
    if "kiosk_face_liveness" not in _columns(conn, "app_settings"):
        op.add_column("app_settings", sa.Column("kiosk_face_liveness", sa.String(12), nullable=False, server_default="BLINK"))


def downgrade() -> None:
    conn = op.get_bind()
    if "kiosk_face_liveness" in _columns(conn, "app_settings"):
        with op.batch_alter_table("app_settings") as batch:
            batch.drop_column("kiosk_face_liveness")
