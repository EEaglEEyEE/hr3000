"""Gutschrift je Abwesenheitstag bei flexiblen Modellen (Absence.credit_manual + absence_credit_days).

HR legt fest, welche Tage einer Abwesenheit mit wie vielen Stunden zählen – das ersetzt die automatische
Gutschrift dieser Abwesenheit an allen ihren Tagen (Tage ohne Eintrag = 0, auch Wochenende möglich)."""
from datetime import UTC, date, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Absence,
    AbsenceCreditDay,
    Account,
    AuditAction,
    AuditLogEntry,
    Employee,
    HrRole,
    Location,
    OvertimeBalance,
    PeriodClosure,
    PeriodStatus,
    Tenant,
)
from app.services.auth_service import hash_password
from app.services.timesheet_service import ensure_balance_current
from app.services.tenant_lifecycle import purge_plan

WEEKLY = {"weekly_hours": 10, "flexible": True, "valid_from": "2025-01-01"}  # Gutschrift Mo–Fr 120 Min.
MONTHLY = {"monthly_hours": 108.5, "flexible": True, "valid_from": "2025-01-01"}  # April: 6510 / 22 = 296 Min.
FIXED = {"weekly_hours": 40, "weekdays": [0, 1, 2, 3, 4], "valid_from": "2025-01-01"}
NOW = datetime(2025, 6, 15, 12, 0)


async def _login(client: AsyncClient, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(db: AsyncSession, client: AsyncClient, model: dict | None = WEEKLY) -> tuple[Employee, dict]:
    location = Location(name="Zentrale", timezone="UTC")
    db.add(location)
    await db.commit()
    await db.refresh(location)
    employee = Employee(
        location_id=location.id, first_name="Fritz", last_name="Flex", employee_number="F1", auto_break_enabled=False,
        login_email="fritz@example.com", password_hash=hash_password("pw"),
    )
    db.add_all([employee, Account(email="admin@example.com", password_hash=hash_password("pw"), role=HrRole.ADMIN)])
    await db.commit()
    await db.refresh(employee)
    admin = await _login(client, "admin@example.com")
    r = await client.patch("/settings", headers=admin, json={"balance_start_date": "2025-04-01"})
    assert r.status_code == 200, r.text
    if model is not None:
        r = await client.put(f"/employees/{employee.id}/work-time-model", headers=admin, json=model)
        assert r.status_code == 200, r.text
    return employee, admin


async def _absence(client: AsyncClient, headers: dict, employee_id: int, first: str, last: str, **extra) -> dict:
    body = {"employee_id": employee_id, "type": extra.pop("type", "VACATION"), "date_from": first, "date_to": last, **extra}
    r = await client.post("/absences", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _credit(client: AsyncClient, headers: dict, absence_id: int, manual: bool, days: dict[str, int] | None = None):
    body = {"manual": manual, "days": [{"date": d, "minutes": m} for d, m in (days or {}).items()]}
    return await client.put(f"/absences/{absence_id}/credit-days", headers=headers, json=body)


async def _actual(client: AsyncClient, headers: dict, employee_id: int, first: str, last: str) -> dict[str, int | None]:
    r = await client.get(f"/employees/{employee_id}/timesheet", headers=headers, params={"from": first, "to": last})
    assert r.status_code == 200, r.text
    return {d["work_date"]: d["actual_minutes"] for d in r.json()}


async def _rows(db: AsyncSession, employee_id: int) -> dict[str, tuple[int, int]]:
    employee = await db.get(Employee, employee_id, populate_existing=True)
    await ensure_balance_current(db, employee)
    rows = (
        await db.execute(
            select(OvertimeBalance).where(OvertimeBalance.employee_id == employee_id)
            .order_by(OvertimeBalance.balance_date).execution_options(populate_existing=True)
        )
    ).scalars().all()
    return {r.balance_date.isoformat(): (r.daily_target_minutes, r.daily_actual_minutes) for r in rows}


# --- Vorschlag ------------------------------------------------------------------------------------------


async def test_proposal_weekly(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    r = await client.get(
        f"/employees/{employee.id}/absence-credit-proposal", headers=admin, params={"from": "2025-04-11", "to": "2025-04-14"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["available"] is True
    assert [(d["date"], d["flexible"], d["holiday"], d["automatic_minutes"], d["suggested_minutes"]) for d in body["days"]] == [
        ("2025-04-11", True, False, 120, 120),
        ("2025-04-12", True, False, 0, 120),  # Samstag: Vorschlag beim Anhaken = Werktag
        ("2025-04-13", True, False, 0, 120),
        ("2025-04-14", True, False, 120, 120),
    ]


async def test_proposal_monthly_half_day_and_holiday(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client, MONTHLY)
    assert (await client.post("/holidays", headers=admin, json={"date": "2025-04-18", "name": "Karfreitag"})).status_code == 201
    r = await client.get(
        f"/employees/{employee.id}/absence-credit-proposal", headers=admin,
        params={"from": "2025-04-17", "to": "2025-04-18", "half_day": "true"},
    )
    days = r.json()["days"]
    assert days[0]["automatic_minutes"] == round(round(6510 / 22) * 0.5) == 148
    assert days[1]["holiday"] is True and days[1]["automatic_minutes"] == 0 and days[1]["suggested_minutes"] == 0


async def test_proposal_fixed_model_not_available(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client, FIXED)
    r = await client.get(
        f"/employees/{employee.id}/absence-credit-proposal", headers=admin, params={"from": "2025-04-07", "to": "2025-04-08"}
    )
    assert r.status_code == 200
    assert r.json()["available"] is False and all(not d["flexible"] for d in r.json()["days"])


@pytest.mark.parametrize("params", [{"from": "2025-04-08", "to": "2025-04-07"}, {"from": "2025-01-01", "to": "2026-01-02"}])
async def test_proposal_invalid_range(client: AsyncClient, db_session: AsyncSession, params) -> None:
    employee, admin = await _setup(db_session, client)
    r = await client.get(f"/employees/{employee.id}/absence-credit-proposal", headers=admin, params=params)
    assert r.status_code == 400 and r.json()["code"] == "INVALID_RANGE"


# --- Gutschrift festlegen ---------------------------------------------------------------------------


async def test_manual_credit_replaces_automatic_weekly(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-13")
    assert list((await _actual(client, admin, employee.id, "2025-04-07", "2025-04-13")).values()) == [120] * 5 + [0, 0]
    # Nur Di (4 Std.) und Sa (2 Std.) – alle anderen Tage zählen 0.
    r = await _credit(client, admin, absence["id"], True, {"2025-04-08": 240, "2025-04-12": 120})
    assert r.status_code == 200, r.text
    assert r.json()["credit_manual"] is True
    assert r.json()["credit_days"] == [{"date": "2025-04-08", "minutes": 240}, {"date": "2025-04-12", "minutes": 120}]
    actual = await _actual(client, admin, employee.id, "2025-04-07", "2025-04-13")
    assert list(actual.values()) == [0, 240, 0, 0, 0, 120, 0]
    rows = await _rows(db_session, employee.id)
    assert rows["2025-04-13"] == (600, 360)
    # Urlaubskonto zählt weiter Werktage
    leave = (await client.get(f"/employees/{employee.id}/leave-entitlement", headers=admin, params={"year": 2025})).json()
    assert leave["used_days"] == 5
    # in der Liste der Abwesenheiten
    listed = (await client.get(f"/employees/{employee.id}/absences", headers=admin)).json()
    assert listed[0]["credit_manual"] is True and len(listed[0]["credit_days"]) == 2


async def test_manual_credit_monthly_model(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client, MONTHLY)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-11", type="SICK")
    assert (await _rows(db_session, employee.id))["2025-04-30"] == (6510, 5 * 296)
    r = await _credit(client, admin, absence["id"], True, {"2025-04-09": 300, "2025-04-10": 300})
    assert r.status_code == 200, r.text
    assert (await _rows(db_session, employee.id))["2025-04-30"] == (6510, 600)


async def test_manual_credit_all_zero(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-09")
    r = await _credit(client, admin, absence["id"], True, {})
    assert r.status_code == 200 and r.json()["credit_manual"] is True and r.json()["credit_days"] == []
    actual = await _actual(client, admin, employee.id, "2025-04-07", "2025-04-09")
    assert list(actual.values()) == [0, 0, 0]
    days = (await client.get(f"/employees/{employee.id}/timesheet", headers=admin, params={"from": "2025-04-07", "to": "2025-04-07"})).json()
    assert days[0]["status"] == "ABSENCE"  # bleibt Abwesenheit, nur ohne Gutschrift
    # Explizite 0 ist dasselbe wie nicht angehakt
    r = await _credit(client, admin, absence["id"], True, {"2025-04-07": 0})
    assert r.status_code == 200
    assert list((await _actual(client, admin, employee.id, "2025-04-07", "2025-04-09")).values()) == [0, 0, 0]


async def test_back_to_automatic(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    await _credit(client, admin, absence["id"], True, {"2025-04-07": 60})
    r = await _credit(client, admin, absence["id"], False)
    assert r.status_code == 200 and r.json()["credit_manual"] is False and r.json()["credit_days"] == []
    assert (await db_session.execute(select(AbsenceCreditDay))).scalars().all() == []
    assert list((await _actual(client, admin, employee.id, "2025-04-07", "2025-04-08")).values()) == [120, 120]
    entries = (await db_session.execute(select(AuditLogEntry).where(AuditLogEntry.action == AuditAction.ABSENCE_CREDIT_CHANGED))).scalars().all()
    assert [e.detail.split(" für ")[0] for e in entries] == ["Gutschrift je Tag festgelegt", "Gutschrift wieder automatisch"]
    assert "1 Tage, 1:00 Std." in entries[0].detail


async def test_half_day_manual(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-07", half_day=True)
    assert (await _actual(client, admin, employee.id, "2025-04-07", "2025-04-07"))["2025-04-07"] == 60
    await _credit(client, admin, absence["id"], True, {"2025-04-07": 90})
    assert (await _actual(client, admin, employee.id, "2025-04-07", "2025-04-07"))["2025-04-07"] == 90


async def test_pending_absence_credit_only_after_approval(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    from tests.absence_helpers import require_vacation_approval

    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    await require_vacation_approval(db_session)
    fritz = await _login(client, "fritz@example.com")
    absence = await _absence(client, fritz, employee.id, "2025-04-07", "2025-04-08")
    assert absence["approval_status"] == "PENDING"
    assert (await _credit(client, admin, absence["id"], True, {"2025-04-08": 30})).status_code == 200
    assert list((await _actual(client, admin, employee.id, "2025-04-07", "2025-04-08")).values()) == [None, None]
    r = await client.patch(f"/absences/{absence['id']}/decide", headers=admin, json={"approve": True})
    assert r.status_code == 200, r.text
    assert list((await _actual(client, admin, employee.id, "2025-04-07", "2025-04-08")).values()) == [0, 30]


async def test_fixed_days_ignore_manual_credit(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    """Modellwechsel innerhalb der Abwesenheit: an Tagen mit festem Modell gilt die automatische Gutschrift."""
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    r = await client.put(f"/employees/{employee.id}/work-time-model", headers=admin, json={**FIXED, "valid_from": "2025-04-09"})
    assert r.status_code == 200
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-10")
    r = await _credit(client, admin, absence["id"], True, {"2025-04-07": 30})
    assert r.status_code == 200, r.text
    assert list((await _actual(client, admin, employee.id, "2025-04-07", "2025-04-10")).values()) == [30, 0, 480, 480]
    r = await _credit(client, admin, absence["id"], True, {"2025-04-09": 30})
    assert r.status_code == 400 and r.json()["code"] == "CREDIT_DAY_NOT_FLEXIBLE"


# --- Validierung ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"manual": True, "days": [{"date": "2025-04-07", "minutes": 961}]},
        {"manual": True, "days": [{"date": "2025-04-07", "minutes": -1}]},
        {"manual": True, "days": [{"date": "2025-04-07", "minutes": 60}, {"date": "2025-04-07", "minutes": 30}]},
        {"manual": False, "days": [{"date": "2025-04-07", "minutes": 60}]},
        {"manual": True, "days": [{"date": "kein Datum", "minutes": 60}]},
        {"days": []},
        {"manual": True, "days": [{"date": "2025-04-07"}]},
    ],
)
async def test_invalid_payload_422(client: AsyncClient, db_session: AsyncSession, body) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    r = await client.put(f"/absences/{absence['id']}/credit-days", headers=admin, json=body)
    assert r.status_code == 422


async def test_day_outside_absence(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    r = await _credit(client, admin, absence["id"], True, {"2025-04-09": 60})
    assert r.status_code == 400 and r.json()["code"] == "CREDIT_DAY_OUT_OF_RANGE"


async def test_fixed_model_rejected(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client, FIXED)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    r = await _credit(client, admin, absence["id"], True, {"2025-04-07": 60})
    assert r.status_code == 400 and r.json()["code"] == "CREDIT_NOT_FLEXIBLE"
    assert (await db_session.get(Absence, absence["id"], populate_existing=True)).credit_manual is False


@pytest.mark.parametrize("category", ["UNPAID", "TIME_OFF_IN_LIEU"])
async def test_types_without_credit_rejected(client: AsyncClient, db_session: AsyncSession, category: str) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08", type=category)
    r = await _credit(client, admin, absence["id"], True, {"2025-04-07": 60})
    assert r.status_code == 400 and r.json()["code"] == "CREDIT_NOT_FOR_TYPE"


async def test_hour_entries_rejected(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-07", type="SICK", duration_minutes=120)
    r = await _credit(client, admin, absence["id"], True, {"2025-04-07": 60})
    assert r.status_code == 400 and r.json()["code"] == "CREDIT_NOT_FOR_HOURS"


async def test_holiday_day_rejected(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    assert (await client.post("/holidays", headers=admin, json={"date": "2025-04-18", "name": "Karfreitag"})).status_code == 201
    absence = await _absence(client, admin, employee.id, "2025-04-17", "2025-04-18")
    r = await _credit(client, admin, absence["id"], True, {"2025-04-18": 60})
    assert r.status_code == 400 and r.json()["code"] == "CREDIT_DAY_HOLIDAY"


async def test_closed_period_blocks(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    now = datetime.now(UTC).replace(tzinfo=None)
    db_session.add(
        PeriodClosure(
            tenant_id=1, employee_id=employee.id, year=2025, month=4, status=PeriodStatus.CLOSED,
            target_minutes=0, actual_minutes=0, delta_minutes=0, balance_end_minutes=0, submitted_at=now, closed_at=now,
        )
    )
    await db_session.commit()
    r = await _credit(client, admin, absence["id"], True, {"2025-04-07": 60})
    assert r.status_code == 409 and r.json()["code"] == "PERIOD_LOCKED"
    assert (await db_session.execute(select(AbsenceCreditDay))).scalars().all() == []


# --- Berechtigungen und Mandantentrennung ----------------------------------------------------------------


async def test_employee_and_foreign_supervisor_cannot_set(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    db_session.add(Account(email="sup@example.com", password_hash=hash_password("pw"), role=HrRole.SUPERVISOR))
    await db_session.commit()
    fritz = await _login(client, "fritz@example.com")
    r = await _credit(client, fritz, absence["id"], True, {"2025-04-07": 600})
    assert r.status_code in (401, 403)
    r = await client.get(
        f"/employees/{employee.id}/absence-credit-proposal", headers=fritz, params={"from": "2025-04-07", "to": "2025-04-08"}
    )
    assert r.status_code in (401, 403)
    sup = await _login(client, "sup@example.com")
    r = await _credit(client, sup, absence["id"], True, {"2025-04-07": 600})
    assert r.status_code in (403, 404)
    assert (await db_session.execute(select(AbsenceCreditDay))).scalars().all() == []


async def test_other_tenant_isolated(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    db_session.add(Tenant(id=2, subdomain="other", name="Other"))
    await db_session.flush()
    location = Location(tenant_id=2, name="Fremd", timezone="UTC")
    db_session.add(location)
    await db_session.flush()
    foreign = Employee(tenant_id=2, location_id=location.id, first_name="Fremd", last_name="Firma", employee_number="X1")
    db_session.add(foreign)
    await db_session.flush()
    foreign_absence = Absence(employee_id=foreign.id, type="VACATION", date_from=date(2025, 4, 7), date_to=date(2025, 4, 8))
    db_session.add(foreign_absence)
    await db_session.commit()
    r = await _credit(client, admin, foreign_absence.id, True, {"2025-04-07": 60})
    assert r.status_code == 404
    r = await client.get(
        f"/employees/{foreign.id}/absence-credit-proposal", headers=admin, params={"from": "2025-04-07", "to": "2025-04-08"}
    )
    assert r.status_code == 404
    # Löschen einer Firma erfasst die Gutschriften über die Abwesenheit
    scopes = {scope.table.name: scope for scope in purge_plan(2)}
    assert "absence_credit_days" in scopes
    db_session.add(AbsenceCreditDay(absence_id=foreign_absence.id, date=date(2025, 4, 7), minutes=60))
    await db_session.commit()
    own = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    await _credit(client, admin, own["id"], True, {"2025-04-07": 30})
    hits = (await db_session.execute(select(AbsenceCreditDay.absence_id).where(scopes["absence_credit_days"].condition))).scalars().all()
    assert hits == [foreign_absence.id]


# --- Folgen von Änderungen an der Abwesenheit ------------------------------------------------------------


async def test_range_change_prunes_days(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-11")
    await _credit(client, admin, absence["id"], True, {"2025-04-07": 60, "2025-04-10": 90})
    r = await client.patch(f"/absences/{absence['id']}", headers=admin, json={"date_to": "2025-04-08"})
    assert r.status_code == 200, r.text
    assert r.json()["credit_days"] == [{"date": "2025-04-07", "minutes": 60}]
    # Neue Tage im erweiterten Zeitraum zählen 0, solange festgelegt
    r = await client.patch(f"/absences/{absence['id']}", headers=admin, json={"date_to": "2025-04-09"})
    assert list((await _actual(client, admin, employee.id, "2025-04-07", "2025-04-09")).values()) == [60, 0, 0]


async def test_type_change_to_unpaid_resets(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08", type="SICK")
    await _credit(client, admin, absence["id"], True, {"2025-04-07": 60})
    r = await client.patch(f"/absences/{absence['id']}", headers=admin, json={"type": "UNPAID"})
    assert r.status_code == 200, r.text
    assert r.json()["credit_manual"] is False and r.json()["credit_days"] == []


async def test_delete_absence_removes_days(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    absence = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08")
    await _credit(client, admin, absence["id"], True, {"2025-04-07": 60})
    assert (await client.delete(f"/absences/{absence['id']}", headers=admin)).status_code == 204
    assert (await db_session.execute(select(AbsenceCreditDay))).scalars().all() == []


async def test_sick_during_vacation_moves_days(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    vacation = await _absence(client, admin, employee.id, "2025-04-07", "2025-04-11")
    await _credit(client, admin, vacation["id"], True, {"2025-04-07": 60, "2025-04-09": 70, "2025-04-11": 80})
    r = await client.post(
        "/absences", headers=admin,
        json={"employee_id": employee.id, "type": "SICK", "date_from": "2025-04-09", "date_to": "2025-04-09", "split_vacation": True},
    )
    assert r.status_code == 201, r.text
    absences = {a["date_from"]: a for a in (await client.get(f"/employees/{employee.id}/absences", headers=admin)).json()}
    assert absences["2025-04-07"]["credit_days"] == [{"date": "2025-04-07", "minutes": 60}]
    assert absences["2025-04-10"]["credit_manual"] is True
    assert absences["2025-04-10"]["credit_days"] == [{"date": "2025-04-11", "minutes": 80}]
    assert absences["2025-04-09"]["credit_manual"] is False
    actual = await _actual(client, admin, employee.id, "2025-04-07", "2025-04-11")
    assert list(actual.values()) == [60, 0, 120, 0, 80]
