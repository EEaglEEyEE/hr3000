"""Gesichtsprüfung am Tablet: Vorlagen verschlüsselt speichern, vergleichen, löschen.

Datenschutz: nur Merkmalsvektoren, nie Bilder; Vorlage mit ENCRYPTION_KEY verschlüsselt; der Vergleich
läuft im Backend, die Antwort enthält nur „passt/passt nicht“ (kein Ähnlichkeitswert)."""

import base64
import math
import struct
from datetime import UTC, datetime, timedelta

import jwt

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import EmployeeFaceTemplate
from app.services.secret_box import decrypt_secret, encrypt_secret

# Nach bestandener Gesichtsprüfung am Tablet ersetzt dieser Nachweis den PIN beim Stempeln. Kurz gültig, an
# Mandant, Mitarbeiter und Tablet gebunden (kein Mitnehmen an ein anderes Gerät), nicht übertragbar.
FACE_PROOF_TTL_SECONDS = 120
_PROOF_TYPE = "face_proof"

MIN_THRESHOLD_PERCENT = 30
MAX_THRESHOLD_PERCENT = 90
DEFAULT_THRESHOLD_PERCENT = 55


def encode_vector(vector: list[float]) -> str:
    """float32 little-endian → Base64 → verschlüsselt."""
    raw = struct.pack(f"<{len(vector)}f", *vector)
    return encrypt_secret(base64.b64encode(raw).decode("ascii"))


def decode_vector(token: str, dimensions: int) -> list[float] | None:
    """None, wenn nicht entschlüsselbar (Schlüssel gewechselt) oder Länge nicht passt."""
    plain = decrypt_secret(token)
    if plain is None:
        return None
    try:
        raw = base64.b64decode(plain.encode("ascii"), validate=True)
    except ValueError:
        return None
    if len(raw) != 4 * dimensions:
        return None
    return list(struct.unpack(f"<{dimensions}f", raw))


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        raise ValueError("Vektoren verschieden lang")
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def clamp_threshold(percent: int | None) -> int:
    if percent is None:
        return DEFAULT_THRESHOLD_PERCENT
    return max(MIN_THRESHOLD_PERCENT, min(MAX_THRESHOLD_PERCENT, percent))


def matches(candidate: list[float], template: list[float], threshold_percent: int) -> bool:
    return cosine(candidate, template) >= clamp_threshold(threshold_percent) / 100


async def get_template(db: AsyncSession, tenant_id: int, employee_id: int) -> EmployeeFaceTemplate | None:
    return (
        await db.execute(
            select(EmployeeFaceTemplate).where(
                EmployeeFaceTemplate.tenant_id == tenant_id, EmployeeFaceTemplate.employee_id == employee_id
            )
        )
    ).scalar_one_or_none()


async def delete_template(db: AsyncSession, tenant_id: int, employee_id: int) -> bool:
    """True, wenn eine Vorlage gelöscht wurde. Ohne commit (der Aufrufer committet)."""
    result = await db.execute(
        delete(EmployeeFaceTemplate).where(
            EmployeeFaceTemplate.tenant_id == tenant_id, EmployeeFaceTemplate.employee_id == employee_id
        )
    )
    return (result.rowcount or 0) > 0


async def employees_with_template(db: AsyncSession, tenant_id: int, employee_ids: list[int]) -> set[int]:
    if not employee_ids:
        return set()
    rows = await db.execute(
        select(EmployeeFaceTemplate.employee_id).where(
            EmployeeFaceTemplate.tenant_id == tenant_id, EmployeeFaceTemplate.employee_id.in_(employee_ids)
        )
    )
    return {row[0] for row in rows}


def issue_proof(tenant_id: int, employee_id: int, device_id: int, ttl_seconds: int = FACE_PROOF_TTL_SECONDS) -> str:
    now = datetime.now(UTC)
    payload = {
        "type": _PROOF_TYPE,
        "tid": tenant_id,
        "sub": str(employee_id),
        "did": device_id,
        "iat": now,
        "exp": now + timedelta(seconds=ttl_seconds),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def check_proof(token: str | None, tenant_id: int, employee_id: int, device_id: int) -> bool:
    """Gültig: richtige Signatur, nicht abgelaufen, für genau diesen Mandanten, Mitarbeiter und dieses Tablet."""
    if not token:
        return False
    try:
        data = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.InvalidTokenError:
        return False
    return (
        data.get("type") == _PROOF_TYPE
        and data.get("tid") == tenant_id
        and data.get("sub") == str(employee_id)
        and data.get("did") == device_id
    )
