"""Gesichtsprüfung am Tablet: freiwillig je Mitarbeiter, biometrisch (Vorlage verschlüsselt, Server vergleicht)."""
import math
from datetime import date
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, AuditAction, AuditLogEntry, Device, Employee, EmployeeFaceTemplate, HrRole, Location
from app.schemas.face import CONSENT_VERSION, FaceRegisterRequest, FaceVector
from app.services import face_service
from app.services.auth_service import hash_password
from app.services.pairing_service import token_hash

DIM = 64
MODEL = "sface-2021dec"


def unit(index: int = 0, dim: int = DIM) -> list[float]:
    """Einheitsvektor entlang einer Achse (zwei verschiedene Achsen sind orthogonal)."""
    v = [0.0] * dim
    v[index] = 1.0
    return v


def blend(a: list[float], b: list[float], weight_b: float) -> list[float]:
    """Gemisch zweier Einheitsvektoren, wieder auf Länge 1 (Kosinus zu a = 1/sqrt(1+w²))."""
    mixed = [x + weight_b * y for x, y in zip(a, b)]
    norm = math.sqrt(sum(x * x for x in mixed))
    return [x / norm for x in mixed]


# --- Dienst ------------------------------------------------------------------------------------------


def test_vector_roundtrip_is_encrypted_and_exact() -> None:
    vector = blend(unit(0), unit(1), 0.5)
    token = face_service.encode_vector(vector)
    assert token.startswith("gAAAA")  # Fernet, kein Klartext
    decoded = face_service.decode_vector(token, DIM)
    assert decoded is not None and decoded == pytest.approx(vector, abs=1e-6)


def test_decode_rejects_wrong_dimensions_and_garbage() -> None:
    token = face_service.encode_vector(unit(0))
    assert face_service.decode_vector(token, DIM + 1) is None
    assert face_service.decode_vector("kein-token", DIM) is None
    assert face_service.decode_vector(face_service.encrypt_secret("!!!kein base64!!!"), DIM) is None


def test_cosine_basics() -> None:
    assert face_service.cosine(unit(0), unit(0)) == pytest.approx(1.0)
    assert face_service.cosine(unit(0), unit(1)) == pytest.approx(0.0)
    assert face_service.cosine(unit(0), [-x for x in unit(0)]) == pytest.approx(-1.0)
    assert face_service.cosine([0.0] * DIM, unit(0)) == 0.0
    with pytest.raises(ValueError):
        face_service.cosine([1.0], [1.0, 0.0])


def test_threshold_is_clamped_and_matches_at_boundary() -> None:
    assert face_service.clamp_threshold(None) == 55
    assert face_service.clamp_threshold(5) == 30
    assert face_service.clamp_threshold(99) == 90
    # Kosinus genau auf der Schwelle zählt als passend
    candidate = [0.5, math.sqrt(0.75)] + [0.0] * (DIM - 2)
    assert face_service.cosine(candidate, unit(0)) == pytest.approx(0.5)
    assert face_service.matches(candidate, unit(0), 50)
    assert not face_service.matches(candidate, unit(0), 51)


# --- Schema ------------------------------------------------------------------------------------------


def test_vector_schema_limits() -> None:
    FaceVector(embedding=unit(0), model_id=MODEL)
    FaceVector(embedding=unit(0, 512), model_id=MODEL)
    for bad in (unit(0, 63), unit(0, 513), [0.0] * DIM, [2.0] + [0.0] * (DIM - 1), [float("inf")] + [0.0] * (DIM - 1)):
        with pytest.raises(ValidationError):
            FaceVector(embedding=bad, model_id=MODEL)
    for bad_model in ("", "ab", "Großbuchstaben", "x" * 51, "mit leerzeichen"):
        with pytest.raises(ValidationError):
            FaceVector(embedding=unit(0), model_id=bad_model)


def test_register_requires_consent_and_pin_format() -> None:
    base = dict(embedding=unit(0), model_id=MODEL, employee_id=1, pin="1234", consent=True, consent_version=1)
    FaceRegisterRequest(**base)
    for change in ({"consent": False}, {"pin": "12"}, {"pin": "abcd"}, {"pin": "123456789"}, {"consent_version": 0}):
        with pytest.raises(ValidationError):
            FaceRegisterRequest(**{**base, **change})


# --- API ---------------------------------------------------------------------------------------------


async def _setup(db_session: AsyncSession, client: AsyncClient, *, enable: bool = True):
    location = Location(name="Zentrale", timezone="UTC")
    other_location = Location(name="Filiale", timezone="UTC")
    db_session.add_all([location, other_location])
    await db_session.commit()
    pia = Employee(
        location_id=location.id, first_name="Pia", last_name="Pin", employee_number="F1", pin_hash=hash_password("1234"),
        login_email="pia@example.com", password_hash=hash_password("pw123456"),
    )
    no_pin = Employee(location_id=location.id, first_name="Nils", last_name="Ohne", employee_number="F2")
    elsewhere = Employee(location_id=other_location.id, first_name="Fritz", last_name="Fern", employee_number="F3", pin_hash=hash_password("1234"))
    no_time = Employee(location_id=location.id, first_name="Zoe", last_name="Zeitlos", employee_number="F4", pin_hash=hash_password("1234"), time_tracking=False)
    device = Device(name="Tablet Eingang", location_id=location.id, token_hash=token_hash("tok-face"))
    db_session.add_all([pia, no_pin, elsewhere, no_time, device, Account(email="admin@example.com", password_hash=hash_password("pw"), role=HrRole.ADMIN)])
    await db_session.commit()

    async def token(path: str, body: dict) -> dict:
        return {"Authorization": "Bearer " + (await client.post(path, json=body)).json()["access_token"]}

    ctx = SimpleNamespace(
        device_id=device.id,
        location=location, pia=pia, no_pin=no_pin, elsewhere=elsewhere, no_time=no_time,
        device=await token("/auth/device/login", {"device_token": "tok-face"}),
        admin=await token("/auth/login", {"email": "admin@example.com", "password": "pw"}),
        me=await token("/auth/login", {"email": "pia@example.com", "password": "pw123456"}),
    )
    if enable:
        r = await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_enabled": True})
        assert r.status_code == 200, r.text
    return ctx


def _register_body(employee_id: int, vector: list[float] | None = None, **over) -> dict:
    return {
        "employee_id": employee_id, "pin": "1234", "embedding": vector or unit(0), "model_id": MODEL,
        "consent": True, "consent_version": CONSENT_VERSION, **over,
    }


async def _audit(db_session: AsyncSession, action: AuditAction) -> list[AuditLogEntry]:
    rows = await db_session.execute(select(AuditLogEntry).where(AuditLogEntry.action == action).order_by(AuditLogEntry.id))
    return list(rows.scalars())


async def test_feature_is_off_by_default(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client, enable=False)
    config = await client.get("/device/config", headers=ctx.device)
    assert config.json()["face_enabled"] is False
    settings = (await client.get("/settings", headers=ctx.admin)).json()
    assert settings["kiosk_face_enabled"] is False and settings["kiosk_face_threshold_percent"] == 55
    r = await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    assert r.status_code == 403 and r.json()["code"] == "FACE_DISABLED"
    r = await client.post("/device/face/verify", headers=ctx.device, json={"employee_id": ctx.pia.id, "embedding": unit(0), "model_id": MODEL})
    assert r.status_code == 403 and r.json()["code"] == "FACE_DISABLED"


async def test_settings_switch_and_threshold_bounds(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    assert (await client.get("/device/config", headers=ctx.device)).json()["face_enabled"] is True
    for percent in (29, 91, -1):
        assert (await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_threshold_percent": percent})).status_code == 422
    for percent in (30, 90, 65):
        r = await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_threshold_percent": percent})
        assert r.status_code == 200 and r.json()["kiosk_face_threshold_percent"] == percent


async def test_register_checks(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    url = "/device/face/register"
    r = await client.post(url, headers=ctx.device, json=_register_body(ctx.pia.id, pin="9999"))
    assert r.status_code == 401 and r.json()["code"] == "PIN_INVALID"
    r = await client.post(url, headers=ctx.device, json=_register_body(ctx.no_pin.id))
    assert r.status_code == 400 and r.json()["code"] == "PIN_NOT_CONFIGURED"
    for other in (ctx.elsewhere, ctx.no_time):
        assert (await client.post(url, headers=ctx.device, json=_register_body(other.id))).status_code == 404
    assert (await client.post(url, headers=ctx.device, json=_register_body(99999))).status_code == 404
    r = await client.post(url, headers=ctx.device, json=_register_body(ctx.pia.id, consent_version=CONSENT_VERSION + 1))
    assert r.status_code == 409 and r.json()["code"] == "CONSENT_VERSION_OUTDATED"
    assert (await client.post(url, headers=ctx.device, json=_register_body(ctx.pia.id, consent=False))).status_code == 422
    assert (await client.post(url, headers=ctx.device, json=_register_body(ctx.pia.id, vector=unit(0, 10)))).status_code == 422
    # nur Tablets
    r = await client.post(url, headers=ctx.admin, json=_register_body(ctx.pia.id))
    assert r.status_code == 403 and r.json()["code"] == "DEVICE_REQUIRED"
    assert (await client.post(url, json=_register_body(ctx.pia.id))).status_code in (401, 403)
    assert (await db_session.execute(select(EmployeeFaceTemplate))).first() is None


async def test_register_stores_encrypted_template_with_audit(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    r = await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id, blend(unit(0), unit(1), 0.3)))
    assert r.status_code == 204, r.text
    template = (await db_session.execute(select(EmployeeFaceTemplate))).scalar_one()
    assert template.employee_id == ctx.pia.id and template.dimensions == DIM and template.model_id == MODEL
    assert template.consent_version == CONSENT_VERSION and template.template_encrypted.startswith("gAAAA")
    entry = (await _audit(db_session, AuditAction.EMPLOYEE_FACE_REGISTERED))[0]
    assert entry.entity_id == ctx.pia.id and "Tablet Eingang" in entry.detail and "embedding" not in entry.detail.lower()

    status = (await client.get(f"/employees/{ctx.pia.id}/face", headers=ctx.admin)).json()
    assert status["registered"] is True and status["consent_version"] == CONSENT_VERSION and status["model_id"] == MODEL
    # Kein Vektor in irgendeiner Antwort
    assert "embedding" not in str(status) and "template" not in str(status)

    # erneutes Registrieren ersetzt die Vorlage (kein zweiter Eintrag)
    r = await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id, unit(5)))
    assert r.status_code == 204
    assert len((await db_session.execute(select(EmployeeFaceTemplate))).scalars().all()) == 1
    assert "ersetzt" in (await _audit(db_session, AuditAction.EMPLOYEE_FACE_REGISTERED))[-1].detail


async def test_verify_match_and_mismatch(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id, unit(0)))
    url = "/device/face/verify"

    def body(vector, **over):
        return {"employee_id": ctx.pia.id, "embedding": vector, "model_id": MODEL, **over}

    r = await client.post(url, headers=ctx.device, json=body(unit(0)))
    assert r.status_code == 200 and r.json()["match"] is True and r.json()["proof"]  # kein Ähnlichkeitswert
    assert (await client.post(url, headers=ctx.device, json=body(unit(1)))).json() == {"match": False, "proof": None}
    # Kosinus ≈ 0,894 (Gewicht 0,5) → passt bei 55 %, nicht bei 90 %
    near = blend(unit(0), unit(1), 0.5)
    assert (await client.post(url, headers=ctx.device, json=body(near))).json()["match"] is True
    await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_threshold_percent": 90})
    assert (await client.post(url, headers=ctx.device, json=body(near))).json()["match"] is False


async def test_verify_errors(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    url = "/device/face/verify"

    def body(employee_id, vector=None, **over):
        return {"employee_id": employee_id, "embedding": vector or unit(0), "model_id": MODEL, **over}

    r = await client.post(url, headers=ctx.device, json=body(ctx.pia.id))
    assert r.status_code == 404 and r.json()["code"] == "FACE_NOT_REGISTERED"
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    r = await client.post(url, headers=ctx.device, json=body(ctx.pia.id, model_id="anderes-modell"))
    assert r.status_code == 409 and r.json()["code"] == "FACE_MODEL_MISMATCH"
    r = await client.post(url, headers=ctx.device, json=body(ctx.pia.id, unit(0, 128)))
    assert r.status_code == 409 and r.json()["code"] == "FACE_TEMPLATE_UNUSABLE"
    assert (await client.post(url, headers=ctx.device, json=body(ctx.elsewhere.id))).status_code == 404
    r = await client.post(url, headers=ctx.admin, json=body(ctx.pia.id))
    assert r.status_code == 403 and r.json()["code"] == "DEVICE_REQUIRED"


async def test_verify_locks_after_repeated_failures_and_success_resets(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    url = "/device/face/verify"
    wrong = {"employee_id": ctx.pia.id, "embedding": unit(3), "model_id": MODEL}
    right = {"employee_id": ctx.pia.id, "embedding": unit(0), "model_id": MODEL}
    for _ in range(7):
        assert (await client.post(url, headers=ctx.device, json=wrong)).json()["match"] is False
    assert (await client.post(url, headers=ctx.device, json=right)).json()["match"] is True  # Erfolg setzt zurück
    for _ in range(8):
        await client.post(url, headers=ctx.device, json=wrong)
    r = await client.post(url, headers=ctx.device, json=right)
    assert r.status_code == 429 and r.json()["code"] == "FACE_LOCKED"


async def test_unusable_template_after_key_change_is_reported(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    template = (await db_session.execute(select(EmployeeFaceTemplate))).scalar_one()
    template.template_encrypted = "gAAAAA-nicht-mehr-entschluesselbar"
    await db_session.commit()
    r = await client.post("/device/face/verify", headers=ctx.device, json={"employee_id": ctx.pia.id, "embedding": unit(0), "model_id": MODEL})
    assert r.status_code == 409 and r.json()["code"] == "FACE_TEMPLATE_UNUSABLE"


async def test_fallback_needs_pin_and_is_logged(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    url = "/device/face/fallback"
    r = await client.post(url, headers=ctx.device, json={"employee_id": ctx.pia.id, "pin": "0000"})
    assert r.status_code == 401 and r.json()["code"] == "PIN_INVALID"
    assert await _audit(db_session, AuditAction.EMPLOYEE_FACE_FALLBACK) == []
    assert (await client.post(url, headers=ctx.device, json={"employee_id": ctx.pia.id, "pin": "1234"})).status_code == 204
    entries = await _audit(db_session, AuditAction.EMPLOYEE_FACE_FALLBACK)
    assert len(entries) == 1 and entries[0].entity_id == ctx.pia.id and "PIN" in entries[0].detail
    r = await client.post(url, headers=ctx.device, json={"employee_id": ctx.no_pin.id, "pin": "1234"})
    assert r.status_code == 400 and r.json()["code"] == "PIN_NOT_CONFIGURED"
    assert (await client.post(url, headers=ctx.admin, json={"employee_id": ctx.pia.id, "pin": "1234"})).status_code == 403


async def test_remove_at_tablet_even_when_feature_is_switched_off(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_enabled": False})
    url = "/device/face/remove"
    assert (await client.post(url, headers=ctx.device, json={"employee_id": ctx.pia.id, "pin": "9999"})).status_code == 401
    assert (await db_session.execute(select(EmployeeFaceTemplate))).first() is not None
    assert (await client.post(url, headers=ctx.device, json={"employee_id": ctx.pia.id, "pin": "1234"})).status_code == 204
    assert (await db_session.execute(select(EmployeeFaceTemplate))).first() is None
    assert len(await _audit(db_session, AuditAction.EMPLOYEE_FACE_REMOVED)) == 1
    # nichts mehr zu löschen: kein weiterer Protokolleintrag
    assert (await client.post(url, headers=ctx.device, json={"employee_id": ctx.pia.id, "pin": "1234"})).status_code == 204
    assert len(await _audit(db_session, AuditAction.EMPLOYEE_FACE_REMOVED)) == 1


async def test_hr_and_self_service_can_withdraw(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    assert (await client.get("/me/face", headers=ctx.me)).json()["registered"] is True
    assert (await client.delete("/me/face", headers=ctx.me)).status_code == 204
    assert (await client.get("/me/face", headers=ctx.me)).json() == {"registered": False, "registered_at": None, "consent_version": None, "model_id": None}
    assert "eigenen Bereich" in (await _audit(db_session, AuditAction.EMPLOYEE_FACE_REMOVED))[0].detail

    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    assert (await client.delete(f"/employees/{ctx.pia.id}/face", headers=ctx.admin)).status_code == 204
    assert (await client.get(f"/employees/{ctx.pia.id}/face", headers=ctx.admin)).json()["registered"] is False
    assert "HR" in (await _audit(db_session, AuditAction.EMPLOYEE_FACE_REMOVED))[-1].detail
    assert (await client.get("/employees/99999/face", headers=ctx.admin)).status_code == 404
    assert (await client.delete("/employees/99999/face", headers=ctx.admin)).status_code == 404
    # Tablets und gewöhnliche Mitarbeiter dürfen fremde Vorlagen weder lesen noch löschen
    assert (await client.get(f"/employees/{ctx.pia.id}/face", headers=ctx.device)).status_code in (401, 403)
    assert (await client.delete(f"/employees/{ctx.pia.id}/face", headers=ctx.me)).status_code in (401, 403)
    # Konto ohne Mitarbeiter hat keinen eigenen Bereich
    assert (await client.get("/me/face", headers=ctx.admin)).status_code == 403


async def test_kiosk_employee_list_marks_face_without_exposing_it(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    r = await client.get(f"/locations/{ctx.location.id}/employees", headers=ctx.device)
    assert r.status_code == 200, r.text
    by_id = {e["id"]: e for e in r.json()}
    assert by_id[ctx.pia.id]["has_face"] is True and by_id[ctx.no_pin.id]["has_face"] is False
    assert "embedding" not in r.text and "template" not in r.text


async def test_anonymize_deletes_template(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id))
    ctx.pia.termination_date = date(2026, 1, 31)
    await db_session.commit()
    r = await client.post(f"/employees/{ctx.pia.id}/anonymize", headers=ctx.admin)
    assert r.status_code == 200, r.text
    assert (await db_session.execute(select(EmployeeFaceTemplate))).first() is None


async def test_data_export_lists_face_metadata_but_never_the_template(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    before = await client.get(f"/employees/{ctx.pia.id}/data-export", headers=ctx.admin)
    assert before.status_code == 200 and before.json()["face_verification"] is None
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(ctx.pia.id, blend(unit(0), unit(1), 0.3)))
    after = (await client.get(f"/employees/{ctx.pia.id}/data-export", headers=ctx.admin)).json()
    assert after["face_verification"]["consent_version"] == CONSENT_VERSION and after["face_verification"]["model_id"] == MODEL
    template = (await db_session.execute(select(EmployeeFaceTemplate))).scalar_one()
    assert template.template_encrypted not in str(after) and "embedding" not in str(after)


# --- Gesichtsnachweis ersetzt den PIN beim Stempeln ------------------------------------------------


def _punch(employee_id: int, key: str, **extra) -> dict:
    return {"employee_id": employee_id, "punch_type": "COME", "timestamp_utc": "2026-08-10T08:00:00Z", "idempotency_key": key, **extra}


async def _proof(client: AsyncClient, ctx, employee=None) -> str:
    employee = employee or ctx.pia
    await client.post("/device/face/register", headers=ctx.device, json=_register_body(employee.id))
    r = await client.post("/device/face/verify", headers=ctx.device, json={"employee_id": employee.id, "embedding": unit(0), "model_id": MODEL})
    assert r.json()["match"] is True
    return r.json()["proof"]


async def _require_pin(client: AsyncClient, ctx) -> None:
    assert (await client.patch("/settings", headers=ctx.admin, json={"require_pin_for_punch": True})).status_code == 200


def test_proof_helpers_bind_to_tenant_employee_and_device() -> None:
    token = face_service.issue_proof(1, 7, 3)
    assert face_service.check_proof(token, 1, 7, 3)
    for args in ((2, 7, 3), (1, 8, 3), (1, 7, 4)):
        assert not face_service.check_proof(token, *args)
    assert not face_service.check_proof(None, 1, 7, 3)
    assert not face_service.check_proof("", 1, 7, 3)
    assert not face_service.check_proof("kein.jwt.token", 1, 7, 3)
    assert not face_service.check_proof(token + "x", 1, 7, 3)
    assert not face_service.check_proof(face_service.issue_proof(1, 7, 3, ttl_seconds=-5), 1, 7, 3)


async def test_punch_with_proof_needs_no_pin(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await _require_pin(client, ctx)
    # ohne PIN und ohne Nachweis: abgewiesen
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "fp-0"))
    assert r.status_code == 401 and r.json()["code"] == "PIN_INVALID"
    proof = await _proof(client, ctx)
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "fp-1", face_proof=proof))
    assert r.status_code == 201, r.text


async def test_invalid_proofs_are_rejected_with_a_clear_code(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await _require_pin(client, ctx)
    proof = await _proof(client, ctx)
    other_device = Device(name="Zweites Tablet", location_id=ctx.location.id, token_hash=token_hash("tok-face-2"))
    db_session.add(other_device)
    await db_session.commit()
    other_headers = {"Authorization": "Bearer " + (await client.post("/auth/device/login", json={"device_token": "tok-face-2"})).json()["access_token"]}

    cases = {
        "anderer Mitarbeiter": (ctx.device, ctx.no_pin.id, proof),
        "anderes Tablet": (other_headers, ctx.pia.id, proof),
        "abgelaufen": (ctx.device, ctx.pia.id, face_service.issue_proof(ctx.pia.tenant_id, ctx.pia.id, ctx.device_id, ttl_seconds=-5)),
        "kaputt": (ctx.device, ctx.pia.id, "kein.gueltiger.nachweis"),
        "manipuliert": (ctx.device, ctx.pia.id, proof[:-3] + "abc"),
    }
    for name, (headers, employee_id, token) in cases.items():
        r = await client.post("/punches", headers=headers, json=_punch(employee_id, f"inv-{name}", face_proof=token))
        assert r.status_code in (400, 401), name
        if employee_id == ctx.pia.id:
            assert r.json()["code"] == "FACE_PROOF_INVALID", name


async def test_proof_is_ignored_when_feature_is_off_and_pin_still_works(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await _require_pin(client, ctx)
    proof = await _proof(client, ctx)
    await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_enabled": False})
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "off-1", face_proof=proof))
    assert r.status_code == 401 and r.json()["code"] == "FACE_PROOF_INVALID"
    # mit PIN klappt es trotzdem (Rückfall)
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "off-2", face_proof=proof, pin="1234"))
    assert r.status_code == 201, r.text


async def test_pin_and_proof_together_still_check_the_pin_when_proof_is_bad(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await _require_pin(client, ctx)
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "pp-1", face_proof="schlecht", pin="9999"))
    assert r.status_code == 401 and r.json()["code"] == "PIN_INVALID"
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "pp-2", face_proof="schlecht", pin="1234"))
    assert r.status_code == 201


async def test_proof_does_not_replace_the_chip_requirement(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    await _require_pin(client, ctx)
    proof = await _proof(client, ctx)
    await client.patch("/settings", headers=ctx.admin, json={"rfid_required": True, "kiosk_rfid_enabled": True})
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "chip-1", face_proof=proof))
    assert r.status_code == 400 and r.json()["code"] == "RFID_REQUIRED"


async def test_proof_field_is_validated(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    r = await client.post("/punches", headers=ctx.device, json=_punch(ctx.pia.id, "len-1", face_proof="x" * 2001))
    assert r.status_code == 422


async def test_liveness_setting_defaults_validates_and_reaches_the_tablet(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx = await _setup(db_session, client)
    assert (await client.get("/settings", headers=ctx.admin)).json()["kiosk_face_liveness"] == "BLINK"
    assert (await client.get("/device/config", headers=ctx.device)).json()["face_liveness"] == "BLINK"
    for value in ("BLINK_OR_TURN", "OFF", "BLINK"):
        r = await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_liveness": value})
        assert r.status_code == 200 and r.json()["kiosk_face_liveness"] == value
        assert (await client.get("/device/config", headers=ctx.device)).json()["face_liveness"] == value
    for bad in ("TURN", "off", "", "BLINK ", 5):
        assert (await client.patch("/settings", headers=ctx.admin, json={"kiosk_face_liveness": bad})).status_code == 422, bad
    # nur Admins ändern Einstellungen
    assert (await client.patch("/settings", headers=ctx.device, json={"kiosk_face_liveness": "OFF"})).status_code in (401, 403)
