"""Flexibles Arbeitszeitmodell mit festen Monatsstunden („Flexibel ohne feste Tage“ + „Monatsstunden (fest)“).

Jeder Kalendermonat hat genau das Monatssoll, egal wie lang er ist: Tagesanteil = Monatssoll / Kalendertage,
abgerechnet am Monatsende (bzw. letzten Beschäftigungstag). Feiertage und Abwesenheiten an Mo–Fr werden mit
Monatssoll / Tage Mo–Fr des Monats gutgeschrieben. Wochenstunden-Modelle bleiben unverändert."""
from datetime import date, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    EmployeeDefaultShift,
    HrRole,
    Location,
    Employee,
    OvertimeBalance,
    TargetPeriod,
    WorkTimeProfileVersion,
)
from app.services.auth_service import hash_password
from app.services.shift_planning_service import is_flexible_monthly
from app.services.timesheet_service import days_in_month, ensure_balance_current, weekdays_in_month
from app.services.workforce_stats_service import weekly_minutes

MONTHLY = 6510  # 108,5 Std.
FLEX_MONTH = {"monthly_hours": 108.5, "flexible": True, "valid_from": "2025-01-01"}
NOW = datetime(2025, 6, 15, 12, 0)


async def _login(client: AsyncClient, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(
    db: AsyncSession, client: AsyncClient, *, model: dict | None = FLEX_MONTH, start: str = "2025-02-01", **employee_kwargs
) -> tuple[Employee, dict]:
    location = Location(name="Zentrale", timezone="UTC")
    db.add(location)
    await db.commit()
    await db.refresh(location)
    employee = Employee(
        location_id=location.id, first_name="Mona", last_name="Monat", employee_number="M1", auto_break_enabled=False,
        login_email="mona@example.com", password_hash=hash_password("pw"), **employee_kwargs,
    )
    db.add_all([employee, Account(email="admin@example.com", password_hash=hash_password("pw"), role=HrRole.ADMIN)])
    await db.commit()
    await db.refresh(employee)
    admin = await _login(client, "admin@example.com")
    r = await client.patch("/settings", headers=admin, json={"balance_start_date": start})
    assert r.status_code == 200, r.text
    if model is not None:
        r = await client.put(f"/employees/{employee.id}/work-time-model", headers=admin, json=model)
        assert r.status_code == 200, r.text
    return employee, admin


async def _rows(db: AsyncSession, employee_id: int) -> dict[str, tuple[int, int, int]]:
    """Kontozeilen: Datum -> (Soll, Ist, Kontostand) – vorher wie beim Lesen des Kontos nachgerechnet."""
    employee = await db.get(Employee, employee_id, populate_existing=True)
    await ensure_balance_current(db, employee)
    rows = (
        await db.execute(
            select(OvertimeBalance)
            .where(OvertimeBalance.employee_id == employee_id)
            .order_by(OvertimeBalance.balance_date)
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    return {
        r.balance_date.isoformat(): (r.daily_target_minutes, r.daily_actual_minutes, r.running_balance_minutes) for r in rows
    }


async def _balance(client: AsyncClient, headers: dict, employee_id: int) -> int:
    r = await client.get(f"/employees/{employee_id}/overtime-balance", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["running_balance_minutes"]


async def _days(client: AsyncClient, headers: dict, employee_id: int, first: str, last: str) -> dict[str, dict]:
    r = await client.get(f"/employees/{employee_id}/timesheet", headers=headers, params={"from": first, "to": last})
    assert r.status_code == 200, r.text
    return {d["work_date"]: d for d in r.json()}


async def _absence(client: AsyncClient, headers: dict, employee_id: int, first: str, last: str, **extra) -> dict:
    body = {"employee_id": employee_id, "type": extra.pop("type", "VACATION"), "date_from": first, "date_to": last, **extra}
    r = await client.post("/absences", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _punch_day(client: AsyncClient, headers: dict, employee_id: int, day: str, hours: int) -> None:
    import uuid

    for punch_type, clock in (("COME", "08:00"), ("GO", f"{8 + hours:02d}:00")):
        r = await client.post(
            "/punches", headers=headers,
            json={"employee_id": employee_id, "punch_type": punch_type, "timestamp_utc": f"{day}T{clock}:00Z",
                  "idempotency_key": str(uuid.uuid4())},
        )
        assert r.status_code == 201, r.text


# --- Hilfsfunktionen (Einheit) -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "day, length, weekdays",
    [
        (date(2025, 2, 10), 28, 20),
        (date(2024, 2, 1), 29, 21),
        (date(2025, 4, 30), 30, 22),
        (date(2025, 3, 31), 31, 21),
        (date(2025, 5, 1), 31, 22),
        (date(2026, 11, 23), 30, 21),
    ],
)
def test_month_lengths(day: date, length: int, weekdays: int) -> None:
    assert days_in_month(day) == length
    assert weekdays_in_month(day) == weekdays


@pytest.mark.parametrize(
    "flexible, target, period, expected",
    [
        (True, 6510, TargetPeriod.MONTHLY, True),
        (True, 480, TargetPeriod.WEEKLY, False),
        (True, None, None, False),  # Soll der Schichtvorlage: bleibt Wochensoll
        (True, 6510, None, False),
        (False, 6510, TargetPeriod.MONTHLY, False),  # feste Monatsstunden
    ],
)
def test_is_flexible_monthly(flexible: bool, target: int | None, period, expected: bool) -> None:
    version = EmployeeDefaultShift(flexible=flexible, target_minutes=target, target_period=period, weekdays_mask=31)
    assert is_flexible_monthly(version) is expected


def test_weekly_minutes_converts_flexible_monthly() -> None:
    monthly = EmployeeDefaultShift(flexible=True, target_minutes=MONTHLY, target_period=TargetPeriod.MONTHLY, weekdays_mask=31)
    weekly = EmployeeDefaultShift(flexible=True, target_minutes=480, target_period=TargetPeriod.WEEKLY, weekdays_mask=31)
    assert weekly_minutes(monthly, None) == round(MONTHLY * 12 / 52)
    assert weekly_minutes(weekly, None) == 480


# --- Arbeitszeitmodell anlegen / Validierung -----------------------------------------------------------


async def test_set_and_read_flexible_monthly_model(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client)
    model = (await client.get(f"/employees/{employee.id}/work-time-model", headers=admin)).json()
    assert model["flexible"] is True and model["monthly_minutes"] == MONTHLY
    assert model["weekly_minutes"] is None and model["weekdays"] == [] and model["day_minutes"] is None
    version = (await db_session.execute(select(EmployeeDefaultShift))).scalar_one()
    assert version.target_period == TargetPeriod.MONTHLY and version.target_minutes == MONTHLY and version.flexible
    history = (await client.get(f"/employees/{employee.id}/work-time-model/history", headers=admin)).json()
    assert history[0]["monthly_minutes"] == MONTHLY and history[0]["flexible"] is True


async def test_weekly_flexible_model_is_stored_as_before(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client, model={"weekly_hours": 8, "flexible": True, "valid_from": "2025-01-01"})
    version = (await db_session.execute(select(EmployeeDefaultShift))).scalar_one()
    assert version.target_period == TargetPeriod.WEEKLY and version.target_minutes == 480
    model = (await client.get(f"/employees/{employee.id}/work-time-model", headers=admin)).json()
    assert model["weekly_minutes"] == 480 and model["monthly_minutes"] is None


@pytest.mark.parametrize("hours", [0, -1, 260.5, 1000, "viel"])
async def test_invalid_flexible_monthly_hours(client: AsyncClient, db_session: AsyncSession, hours) -> None:
    employee, admin = await _setup(db_session, client, model=None)
    body = {"monthly_hours": hours, "flexible": True, "valid_from": "2025-01-01"}
    r = await client.put(f"/employees/{employee.id}/work-time-model", headers=admin, json=body)
    assert r.status_code == 422
    r = await client.post("/work-time-profiles", headers=admin, json={"name": "X", "monthly_hours": hours, "flexible": True})
    assert r.status_code == 422


async def test_flexible_monthly_cannot_combine_with_rotation_or_on_demand(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(db_session, client, model=None)
    for extra in ({"on_demand": True}, {"rotation_weeks": [[8] * 5 + [0, 0], [8] * 5 + [0, 0]]}):
        body = {"monthly_hours": 100, "flexible": True, "valid_from": "2025-01-01", **extra}
        r = await client.put(f"/employees/{employee.id}/work-time-model", headers=admin, json=body)
        assert r.status_code == 422, extra


async def test_fixed_monthly_model_unchanged(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, admin = await _setup(
        db_session, client, model={"monthly_hours": 108.5, "weekdays": [0, 1, 2, 3, 4], "valid_from": "2025-01-01"}
    )
    model = (await client.get(f"/employees/{employee.id}/work-time-model", headers=admin)).json()
    assert model["flexible"] is False and model["weekdays"] == [0, 1, 2, 3, 4] and model["monthly_minutes"] == MONTHLY
    r = await client.put(
        f"/employees/{employee.id}/work-time-model", headers=admin,
        json={"monthly_hours": 108.5, "valid_from": "2025-01-01"},
    )
    assert r.status_code == 422  # feste Monatsstunden brauchen Arbeitstage


async def test_audit_mentions_monthly_flexible(client: AsyncClient, db_session: AsyncSession) -> None:
    from app.models import AuditLogEntry

    await _setup(db_session, client)
    details = [e.detail or "" for e in (await db_session.execute(select(AuditLogEntry))).scalars().all()]
    assert any("108.5 h/Monat" in d and "flexibel ohne feste Tage (Monatsstunden)" in d for d in details)


# --- Monatsabrechnung -----------------------------------------------------------------------------------


async def test_month_target_is_exact_for_28_30_31_days(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    assert await _balance(client, admin, employee.id) == -4 * MONTHLY  # Feb–Mai abgerechnet, Juni läuft
    rows = await _rows(db_session, employee.id)
    # Nur die Monatsenden tragen eine Zeile – genau das Monatssoll, egal wie lang der Monat ist.
    assert rows == {
        "2025-02-28": (MONTHLY, 0, -MONTHLY),
        "2025-03-31": (MONTHLY, 0, -2 * MONTHLY),
        "2025-04-30": (MONTHLY, 0, -3 * MONTHLY),
        "2025-05-31": (MONTHLY, 0, -4 * MONTHLY),
    }


async def test_daily_share_sums_to_month(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    days = await _days(client, admin, employee.id, "2025-04-01", "2025-04-30")
    assert all(d["target_minutes"] is None for d in days.values())  # kein Tagessoll
    from app.services.period_service import build_month_report

    for month in (2, 3, 4, 5):
        assert (await build_month_report(db_session, employee, 2025, month)).target_minutes == MONTHLY


async def test_worked_hours_settle_per_month(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client, start="2025-04-01")
    # April: 13 × 8 Std. = 104 Std. (an beliebigen Tagen, auch Samstag), Mai: 14 × 8 = 112 Std.
    april = ["2025-04-01", "2025-04-02", "2025-04-05", "2025-04-08", "2025-04-09", "2025-04-12", "2025-04-15",
             "2025-04-16", "2025-04-19", "2025-04-22", "2025-04-23", "2025-04-26", "2025-04-29"]
    may = [f"2025-05-{d:02d}" for d in (1, 2, 3, 6, 7, 10, 13, 14, 17, 20, 21, 24, 27, 28)]
    for day in april + may:
        await _punch_day(client, admin, employee.id, day, 8)
    rows = await _rows(db_session, employee.id)
    assert rows["2025-04-30"] == (MONTHLY, 104 * 60, 104 * 60 - MONTHLY)
    assert rows["2025-05-31"] == (MONTHLY, 112 * 60, 216 * 60 - 2 * MONTHLY)
    days = await _days(client, admin, employee.id, "2025-04-05", "2025-04-06")
    assert days["2025-04-05"]["flags"] == []  # Samstag ist nicht „außerplanmäßig“


async def test_mid_month_entry_and_exit_pro_rata(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(
        db_session, client, hire_date=date(2025, 2, 15), termination_date=date(2025, 4, 10)
    )
    rows = await _rows(db_session, employee.id)
    # Februar ab dem 15.: 14 von 28 Tagen, März ganz, April bis zum 10.: 10 von 30 Tagen.
    assert rows == {
        "2025-02-28": (round(MONTHLY * 14 / 28), 0, -3255),
        "2025-03-31": (MONTHLY, 0, -3255 - MONTHLY),
        "2025-04-10": (round(MONTHLY * 10 / 30), 0, -3255 - MONTHLY - 2170),
    }


async def test_current_month_is_not_settled_yet(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(datetime(2025, 3, 31, 12, 0))  # Monatsende ist heute – erst morgen abgerechnet
    employee, admin = await _setup(db_session, client)
    assert await _balance(client, admin, employee.id) == -MONTHLY
    assert "2025-03-31" not in await _rows(db_session, employee.id)
    at_time(datetime(2025, 4, 1, 8, 0))
    from app.services.timesheet_service import invalidate_balance

    await invalidate_balance(db_session, employee.id, date(2025, 3, 31))
    await db_session.commit()
    assert await _balance(client, admin, employee.id) == -2 * MONTHLY


async def test_recalculation_mid_month_keeps_whole_month(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client, start="2025-04-01")
    await _punch_day(client, admin, employee.id, "2025-04-03", 8)
    assert (await _rows(db_session, employee.id))["2025-04-30"] == (MONTHLY, 480, 480 - MONTHLY)
    # Späte Korrektur mitten im Monat: die Neuberechnung beginnt am 21.04., die Monatsabrechnung umfasst
    # trotzdem den ganzen April (die Tage davor werden nur nachgerechnet).
    await _punch_day(client, admin, employee.id, "2025-04-24", 4)
    rows = await _rows(db_session, employee.id)
    assert rows["2025-04-30"] == (MONTHLY, 720, 720 - MONTHLY)
    assert rows["2025-05-31"] == (MONTHLY, 0, 720 - 2 * MONTHLY)


async def test_version_change_mid_month_weekly_to_monthly(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(datetime(2025, 4, 15, 12, 0))
    employee, admin = await _setup(
        db_session, client, model={"weekly_hours": 8, "flexible": True, "valid_from": "2025-01-01"}, start="2025-03-03"
    )
    r = await client.put(
        f"/employees/{employee.id}/work-time-model", headers=admin,
        json={"monthly_hours": 108.5, "flexible": True, "valid_from": "2025-03-16"},
    )
    assert r.status_code == 200, r.text
    rows = await _rows(db_session, employee.id)
    # Wochensoll bis Sa 15.03.: Wochen 3.–9.3. voll, 10.–15.3. sechs Tage (abgerechnet am So 16.03.).
    assert rows["2025-03-09"][0] == 480
    assert rows["2025-03-16"][0] == round(480 * 6 / 7)
    # Monatssoll ab 16.03.: 16 von 31 Märztagen.
    assert rows["2025-03-31"][0] == round(MONTHLY * 16 / 31)
    assert set(rows) == {"2025-03-09", "2025-03-16", "2025-03-31"}


async def test_version_change_mid_month_monthly_to_weekly(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(datetime(2025, 5, 15, 12, 0))
    employee, admin = await _setup(db_session, client, start="2025-04-01")
    r = await client.put(
        f"/employees/{employee.id}/work-time-model", headers=admin,
        json={"weekly_hours": 10, "flexible": True, "valid_from": "2025-04-16"},
    )
    assert r.status_code == 200, r.text
    rows = await _rows(db_session, employee.id)
    # April: 15 von 30 Tagen Monatssoll, abgerechnet am 30.04. Die Woche 28.04.–04.05. wird erst am Sonntag
    # abgerechnet – am 30.04. steht nur der Monatsteil.
    assert rows["2025-04-30"][0] == round(MONTHLY * 15 / 30)
    assert rows["2025-04-20"][0] == round(600 * 5 / 7)  # Mi 16.–So 20.04.
    assert rows["2025-04-27"][0] == 600
    assert rows["2025-05-04"][0] == 600


async def test_monthly_and_weekly_settle_on_same_sunday(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    # 31.08.2025 ist ein Sonntag: Wochenteil (Mo 25.–Do 28.08.) und Monatsteil (29.–31.08.) in einer Zeile.
    at_time(datetime(2025, 9, 10, 12, 0))
    employee, admin = await _setup(
        db_session, client, model={"weekly_hours": 7, "flexible": True, "valid_from": "2025-01-01"}, start="2025-08-25"
    )
    r = await client.put(
        f"/employees/{employee.id}/work-time-model", headers=admin,
        json={"monthly_hours": 108.5, "flexible": True, "valid_from": "2025-08-29"},
    )
    assert r.status_code == 200, r.text
    rows = await _rows(db_session, employee.id)
    assert rows["2025-08-31"][0] == round(420 * 4 / 7) + round(MONTHLY * 3 / 31)
    assert "2025-08-28" not in rows


# --- Gutschrift (automatisch) ---------------------------------------------------------------------------


async def test_holiday_and_absence_auto_credit(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client, start="2025-03-01")
    r = await client.post("/holidays", headers=admin, json={"date": "2025-03-05", "name": "Testfeiertag"})
    assert r.status_code == 201, r.text
    # Urlaub Mo 07.–So 13.04.: fünf Werktage zu 6510 / 22 Mo–Fr im April, Wochenende 0.
    await _absence(client, admin, employee.id, "2025-04-07", "2025-04-13")
    march = await _days(client, admin, employee.id, "2025-03-05", "2025-03-05")
    assert march["2025-03-05"]["actual_minutes"] == round(MONTHLY / 21) == 310
    april = await _days(client, admin, employee.id, "2025-04-07", "2025-04-13")
    per_day = round(MONTHLY / 22)
    assert [april[f"2025-04-{d:02d}"]["actual_minutes"] for d in range(7, 14)] == [per_day] * 5 + [0, 0]
    rows = await _rows(db_session, employee.id)
    assert rows["2025-03-31"][:2] == (MONTHLY, 310)
    assert rows["2025-04-30"][:2] == (MONTHLY, 5 * per_day)
    leave = (await client.get(f"/employees/{employee.id}/leave-entitlement", headers=admin, params={"year": 2025})).json()
    assert leave["used_days"] == 5


async def test_half_day_and_half_holiday(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client, start="2025-04-01")
    await _absence(client, admin, employee.id, "2025-04-14", "2025-04-14", half_day=True)
    r = await client.post("/holidays", headers=admin, json={"date": "2025-04-16", "name": "Halb", "half_day": True})
    assert r.status_code == 201, r.text
    await _absence(client, admin, employee.id, "2025-04-16", "2025-04-16")
    days = await _days(client, admin, employee.id, "2025-04-14", "2025-04-16")
    per_day = round(MONTHLY / 22)
    assert days["2025-04-14"]["actual_minutes"] == round(per_day * 0.5)
    assert days["2025-04-16"]["actual_minutes"] == round(MONTHLY / 22 * 0.5)
    # Halber Feiertag senkt das Monatssoll um einen halben Werktag.
    assert (await _rows(db_session, employee.id))["2025-04-30"][0] == round(MONTHLY - MONTHLY / 22 / 2)


async def test_unpaid_absence_lowers_month_target(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client, start="2025-04-01")
    await _absence(client, admin, employee.id, "2025-04-07", "2025-04-08", type="UNPAID")
    rows = await _rows(db_session, employee.id)
    assert rows["2025-04-30"][:2] == (round(MONTHLY - 2 * MONTHLY / 22), 0)


# --- Hinweis „Monatssoll nicht erreicht“ --------------------------------------------------------------


async def _enable_hint(client: AsyncClient, headers: dict) -> None:
    current = (await client.get("/settings", headers=headers)).json()["disabled_day_flags"]
    r = await client.patch(
        "/settings", headers=headers, json={"disabled_day_flags": [f for f in current if f != "WEEKLY_TARGET_MISSED"]}
    )
    assert r.status_code == 200, r.text


async def test_month_target_missed_hint(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(datetime(2025, 3, 3, 12, 0))
    employee, admin = await _setup(db_session, client, start="2025-02-01")
    await _enable_hint(client, admin)  # gilt ab heute (03.03.)
    at_time(datetime(2025, 5, 10, 12, 0))
    await _punch_day(client, admin, employee.id, "2025-04-02", 8)
    days = await _days(client, admin, employee.id, "2025-02-28", "2025-04-30")
    assert days["2025-02-28"]["flags"] == []  # vor dem Einschalten
    assert days["2025-03-31"]["flags"] == ["MONTHLY_TARGET_MISSED"]
    assert days["2025-04-30"]["flags"] == ["MONTHLY_TARGET_MISSED"]
    assert days["2025-04-29"]["flags"] == []
    open_days = (await client.get("/timesheet/open-days", headers=admin)).json()
    april = next(d for d in open_days if d["work_date"] == "2025-04-30")
    assert april["month_target_minutes"] == MONTHLY and april["month_actual_minutes"] == 480
    assert april["week_target_minutes"] is None


async def test_month_target_reached_no_hint(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(datetime(2025, 4, 1, 12, 0))
    employee, admin = await _setup(db_session, client, model={"monthly_hours": 8, "flexible": True, "valid_from": "2025-01-01"}, start="2025-04-01")
    await _enable_hint(client, admin)
    at_time(datetime(2025, 5, 10, 12, 0))
    await _punch_day(client, admin, employee.id, "2025-04-02", 8)
    days = await _days(client, admin, employee.id, "2025-04-30", "2025-04-30")
    assert days["2025-04-30"]["flags"] == []


async def test_month_hint_off_by_default(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client)
    days = await _days(client, admin, employee.id, "2025-03-31", "2025-03-31")
    assert days["2025-03-31"]["flags"] == []


def test_needs_review_counts_month_hint() -> None:
    from app.models import SummaryStatus
    from app.services.timesheet_service import DayFlag, needs_review

    flags = [DayFlag.MONTHLY_TARGET_MISSED]
    assert needs_review(SummaryStatus.OPEN_MISSING_PUNCH, flags, date(2025, 3, 31), date(2025, 4, 5), exempt=True)
    assert needs_review(SummaryStatus.OPEN_MISSING_PUNCH, flags, date(2025, 3, 31), date(2025, 4, 5), missing_reported=False)
    assert not needs_review(SummaryStatus.OPEN_MISSING_PUNCH, [], date(2025, 3, 31), date(2025, 4, 5), exempt=True)


# --- Arbeitszeitmodelle (Profile) ----------------------------------------------------------------------


async def test_profile_with_flexible_monthly_syncs_to_employee(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(db_session, client, model=None)
    r = await client.post("/work-time-profiles", headers=admin, json={"name": "Aushilfe 108,5", "monthly_hours": 108.5, "flexible": True})
    assert r.status_code == 201, r.text
    profile = r.json()
    assert profile["flexible"] is True and profile["monthly_minutes"] == MONTHLY and profile["weekly_minutes"] is None
    r = await client.put(
        f"/employees/{employee.id}/work-time-profile", headers=admin, json={"profile_id": profile["id"], "valid_from": "2025-02-01"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["monthly_minutes"] == MONTHLY and r.json()["flexible"] is True
    assert await _balance(client, admin, employee.id) == -4 * MONTHLY
    # Neue Modell-Fassung ab 01.04. mit 100 Std. – gilt für alle Zugewiesenen.
    r = await client.put(
        f"/work-time-profiles/{profile['id']}/model", headers=admin,
        json={"monthly_hours": 100, "flexible": True, "valid_from": "2025-04-01"},
    )
    assert r.status_code == 200, r.text
    versions = (
        await db_session.execute(
            select(EmployeeDefaultShift).where(EmployeeDefaultShift.employee_id == employee.id)
            .order_by(EmployeeDefaultShift.valid_from).execution_options(populate_existing=True)
        )
    ).scalars().all()
    assert [(v.target_minutes, v.target_period, v.flexible) for v in versions] == [
        (MONTHLY, TargetPeriod.MONTHLY, True), (6000, TargetPeriod.MONTHLY, True)
    ]
    profile_versions = (await db_session.execute(select(WorkTimeProfileVersion))).scalars().all()
    assert {v.target_period for v in profile_versions} == {TargetPeriod.MONTHLY}
    assert await _balance(client, admin, employee.id) == -2 * MONTHLY - 2 * 6000


# --- Regression: Wochenstunden unverändert -------------------------------------------------------------


async def test_weekly_flexible_unchanged(client: AsyncClient, db_session: AsyncSession, at_time) -> None:
    at_time(NOW)
    employee, admin = await _setup(
        db_session, client, model={"weekly_hours": 8, "flexible": True, "valid_from": "2025-01-01"}, start="2025-03-03",
        termination_date=date(2025, 3, 16),
    )
    await _punch_day(client, admin, employee.id, "2025-03-04", 3)
    await _punch_day(client, admin, employee.id, "2025-03-08", 5)
    await _absence(client, admin, employee.id, "2025-03-10", "2025-03-10")
    rows = await _rows(db_session, employee.id)
    assert rows == {"2025-03-09": (480, 480, 0), "2025-03-16": (480, 96, -384)}
    days = await _days(client, admin, employee.id, "2025-03-10", "2025-03-10")
    assert days["2025-03-10"]["actual_minutes"] == 96
