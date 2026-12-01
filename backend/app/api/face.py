"""Gesichtsprüfung am Kiosk-Tablet als zusätzliche Bestätigung (freiwillig je Mitarbeiter, biometrisch).

Ablauf: Mitarbeiter stimmt am Tablet zu und bestätigt mit dem PIN (register) → beim Stempeln vergleicht der
Server den Merkmalsvektor (verify); nicht bestanden → Weiter mit PIN (fallback, protokolliert). Widerruf am
Tablet (remove), durch HR oder im eigenen Bereich. Bilder verlassen das Tablet nie, Vektoren liegen
verschlüsselt (services/face_service.py)."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_current_actor, get_current_hr_principal
from app.db import get_db
from app.errors import AppError
from app.models import AuditAction, Employee, EmployeeFaceTemplate
from app.schemas.face import (
    CONSENT_VERSION,
    FaceFallbackRequest,
    FaceRegisterRequest,
    FaceRemoveRequest,
    FaceStatusResponse,
    FaceVerifyRequest,
    FaceVerifyResponse,
)
from app.services import face_service, rate_limiter
from app.services.audit_service import log_action
from app.services.auth_service import verify_password
from app.services.settings_service import get_or_create_settings

router = APIRouter(tags=["face"])

FACE_FAILURES = 8
FACE_WINDOW_SECONDS = 300


def _require_device(actor: Actor) -> None:
    if actor.device is None:
        raise AppError(403, "DEVICE_REQUIRED", "Nur für Kiosk-Geräte.")


async def _kiosk_employee(db: AsyncSession, actor: Actor, employee_id: int) -> Employee:
    """Mitarbeiter dieses Tablets (gleicher Mandant und Standort, aktiv, mit Zeiterfassung)."""
    employee = await db.get(Employee, employee_id)
    if (
        employee is None
        or employee.tenant_id != actor.tenant_id
        or not employee.active
        or not employee.time_tracking
        or employee.location_id != actor.device.location_id
    ):
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Mitarbeiter nicht gefunden.")
    return employee


def _check_pin(actor: Actor, employee: Employee, pin: str) -> None:
    if not employee.has_pin:
        raise AppError(400, "PIN_NOT_CONFIGURED", "Für diesen Mitarbeiter ist kein PIN hinterlegt – bitte bei HR melden.")
    key = f"pin:{actor.tenant_id}:{employee.id}"
    rate_limiter.check_rate_limit(key, 5, 300, code="PIN_LOCKED")
    if not verify_password(pin, employee.pin_hash):
        rate_limiter.record_failure(key)
        raise AppError(401, "PIN_INVALID", "PIN falsch.")
    rate_limiter.reset(key)


async def _require_enabled(db: AsyncSession, tenant_id: int):
    settings_row = await get_or_create_settings(db, tenant_id)
    if not settings_row.kiosk_face_enabled:
        raise AppError(403, "FACE_DISABLED", "Die Gesichtsprüfung ist nicht eingeschaltet.")
    return settings_row


def _account_id(employee: Employee) -> int | None:
    return employee.account.id if employee.account is not None else None


@router.post("/device/face/register", status_code=204)
async def register_face(
    payload: FaceRegisterRequest,
    actor: Actor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Mitarbeiter hinterlegt sein Gesicht freiwillig: Einwilligung (aktuelle Textfassung) + eigener PIN."""
    _require_device(actor)
    await _require_enabled(db, actor.tenant_id)
    if payload.consent_version != CONSENT_VERSION:
        raise AppError(409, "CONSENT_VERSION_OUTDATED", "Der Einwilligungstext hat sich geändert – bitte neu öffnen.")
    employee = await _kiosk_employee(db, actor, payload.employee_id)
    _check_pin(actor, employee, payload.pin)

    existing = await face_service.get_template(db, actor.tenant_id, employee.id)
    encrypted = face_service.encode_vector(payload.embedding)
    if existing is None:
        db.add(
            EmployeeFaceTemplate(
                tenant_id=actor.tenant_id,
                employee_id=employee.id,
                template_encrypted=encrypted,
                dimensions=len(payload.embedding),
                model_id=payload.model_id,
                consent_version=payload.consent_version,
                consent_at=datetime.now(UTC).replace(tzinfo=None),
                registered_device_id=actor.device.id,
            )
        )
    else:
        existing.template_encrypted = encrypted
        existing.dimensions = len(payload.embedding)
        existing.model_id = payload.model_id
        existing.consent_version = payload.consent_version
        existing.consent_at = datetime.now(UTC).replace(tzinfo=None)
        existing.registered_device_id = actor.device.id
    log_action(
        db,
        tenant_id=actor.tenant_id,
        actor_account_id=_account_id(employee),
        action=AuditAction.EMPLOYEE_FACE_REGISTERED,
        entity_type="employee",
        entity_id=employee.id,
        detail=f"Gesichtsprüfung am Tablet „{actor.device.name}“ freiwillig eingerichtet (Einwilligung Fassung {payload.consent_version})"
        f"{' – ersetzt die bisherige Vorlage' if existing is not None else ''}",
    )
    await db.commit()


@router.post("/device/face/verify", response_model=FaceVerifyResponse)
async def verify_face(
    payload: FaceVerifyRequest,
    actor: Actor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> FaceVerifyResponse:
    _require_device(actor)
    settings_row = await _require_enabled(db, actor.tenant_id)
    employee = await _kiosk_employee(db, actor, payload.employee_id)
    template = await face_service.get_template(db, actor.tenant_id, employee.id)
    if template is None:
        raise AppError(404, "FACE_NOT_REGISTERED", "Für diesen Mitarbeiter ist keine Gesichtsprüfung eingerichtet.")
    if template.model_id != payload.model_id:
        raise AppError(409, "FACE_MODEL_MISMATCH", "Die Gesichtsprüfung muss neu eingerichtet werden.")
    stored = face_service.decode_vector(template.template_encrypted, template.dimensions)
    if stored is None or len(stored) != len(payload.embedding):
        raise AppError(409, "FACE_TEMPLATE_UNUSABLE", "Die Gesichtsprüfung muss neu eingerichtet werden.")

    key = f"face:{actor.tenant_id}:{employee.id}"
    rate_limiter.check_rate_limit(key, FACE_FAILURES, FACE_WINDOW_SECONDS, code="FACE_LOCKED")
    ok = face_service.matches(payload.embedding, stored, settings_row.kiosk_face_threshold_percent)
    if ok:
        rate_limiter.reset(key)
        return FaceVerifyResponse(
            match=True, proof=face_service.issue_proof(actor.tenant_id, employee.id, actor.device.id)
        )
    rate_limiter.record_failure(key)
    return FaceVerifyResponse(match=False)


@router.post("/device/face/fallback", status_code=204)
async def face_fallback(
    payload: FaceFallbackRequest,
    actor: Actor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Gesicht nicht erkannt: Mitarbeiter bestätigt stattdessen mit dem PIN (Eintrag im Protokoll)."""
    _require_device(actor)
    employee = await _kiosk_employee(db, actor, payload.employee_id)
    _check_pin(actor, employee, payload.pin)
    log_action(
        db,
        tenant_id=actor.tenant_id,
        actor_account_id=_account_id(employee),
        action=AuditAction.EMPLOYEE_FACE_FALLBACK,
        entity_type="employee",
        entity_id=employee.id,
        detail=f"Gesichtsprüfung am Tablet „{actor.device.name}“ nicht bestanden, mit PIN bestätigt",
    )
    await db.commit()


@router.post("/device/face/remove", status_code=204)
async def remove_face_at_kiosk(
    payload: FaceRemoveRequest,
    actor: Actor = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Widerruf am Tablet (PIN-bestätigt): löscht die Vorlage. Geht auch bei ausgeschalteter Funktion."""
    _require_device(actor)
    employee = await _kiosk_employee(db, actor, payload.employee_id)
    _check_pin(actor, employee, payload.pin)
    if await face_service.delete_template(db, actor.tenant_id, employee.id):
        log_action(
            db,
            tenant_id=actor.tenant_id,
            actor_account_id=_account_id(employee),
            action=AuditAction.EMPLOYEE_FACE_REMOVED,
            entity_type="employee",
            entity_id=employee.id,
            detail=f"Gesichtsprüfung am Tablet „{actor.device.name}“ widerrufen, Vorlage gelöscht",
        )
    await db.commit()


def _status(template: EmployeeFaceTemplate | None) -> FaceStatusResponse:
    if template is None:
        return FaceStatusResponse(registered=False)
    return FaceStatusResponse(
        registered=True,
        registered_at=template.consent_at.isoformat() if template.consent_at else None,
        consent_version=template.consent_version,
        model_id=template.model_id,
    )


@router.get("/employees/{employee_id}/face", response_model=FaceStatusResponse)
async def get_employee_face(
    employee_id: int, actor: Actor = Depends(get_current_hr_principal), db: AsyncSession = Depends(get_db)
) -> FaceStatusResponse:
    employee = await db.get(Employee, employee_id)
    if employee is None or employee.tenant_id != actor.tenant_id:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Mitarbeiter nicht gefunden.")
    return _status(await face_service.get_template(db, actor.tenant_id, employee.id))


@router.delete("/employees/{employee_id}/face", status_code=204)
async def delete_employee_face(
    employee_id: int, actor: Actor = Depends(get_current_hr_principal), db: AsyncSession = Depends(get_db)
) -> None:
    """HR löscht die Vorlage (z. B. auf Wunsch des Mitarbeiters)."""
    employee = await db.get(Employee, employee_id)
    if employee is None or employee.tenant_id != actor.tenant_id:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Mitarbeiter nicht gefunden.")
    if await face_service.delete_template(db, actor.tenant_id, employee.id):
        log_action(
            db,
            tenant_id=actor.tenant_id,
            actor_account_id=actor.account.id if actor.account is not None else None,
            action=AuditAction.EMPLOYEE_FACE_REMOVED,
            entity_type="employee",
            entity_id=employee.id,
            detail="Gesichtsprüfung durch HR entfernt, Vorlage gelöscht",
        )
    await db.commit()


@router.get("/me/face", response_model=FaceStatusResponse)
async def get_own_face(actor: Actor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> FaceStatusResponse:
    if actor.employee is None:
        raise AppError(403, "FORBIDDEN", "Nur für Mitarbeiter mit eigenem Login.")
    return _status(await face_service.get_template(db, actor.tenant_id, actor.employee.id))


@router.delete("/me/face", status_code=204)
async def delete_own_face(actor: Actor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> None:
    """Widerruf im eigenen Bereich: löscht die eigene Vorlage."""
    if actor.employee is None:
        raise AppError(403, "FORBIDDEN", "Nur für Mitarbeiter mit eigenem Login.")
    if await face_service.delete_template(db, actor.tenant_id, actor.employee.id):
        log_action(
            db,
            tenant_id=actor.tenant_id,
            actor_account_id=actor.account.id if actor.account is not None else None,
            action=AuditAction.EMPLOYEE_FACE_REMOVED,
            entity_type="employee",
            entity_id=actor.employee.id,
            detail="Gesichtsprüfung im eigenen Bereich widerrufen, Vorlage gelöscht",
        )
    await db.commit()
