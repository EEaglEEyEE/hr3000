from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EmployeeFaceTemplate(Base):
    """Freiwillig hinterlegte Gesichts-Vorlage eines Mitarbeiters für die Bestätigung am Kiosk-Tablet.

    Biometrisches Datum (Art. 9 DSGVO): nur der Merkmalsvektor, nie ein Bild, mit dem ENCRYPTION_KEY
    verschlüsselt. Höchstens eine Vorlage je Mitarbeiter. Entsteht nur durch Einwilligung des
    Mitarbeiters am Tablet (PIN-bestätigt), wird mit Widerruf, Anonymisierung oder Löschen des
    Mitarbeiters gelöscht (siehe services/face_service.py)."""

    __tablename__ = "employee_face_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), unique=True)
    # Fernet-Token (Text) des Vektors als Base64 von float32 little-endian
    template_encrypted: Mapped[str] = mapped_column(Text)
    dimensions: Mapped[int] = mapped_column(Integer)
    # Vektoren verschiedener Modelle sind nicht vergleichbar: nur mit gleicher Kennung abgleichen
    model_id: Mapped[str] = mapped_column(String(50))
    # Fassung des Einwilligungstextes, dem der Mitarbeiter zugestimmt hat
    consent_version: Mapped[int] = mapped_column(Integer)
    consent_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    registered_device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
