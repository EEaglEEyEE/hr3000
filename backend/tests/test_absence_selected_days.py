"""Abwesenheit für einzelne ausgewählte Tage (POST /absences/days): je zusammenhängender Tagesfolge eine
eigene Abwesenheit, alles oder nichts, dieselben Prüfungen wie beim einzelnen Anlegen."""
from datetime import date

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Absence, Account, Employee, HrRole, Location
from app.schemas.absence import AbsenceDaysCreateRequest, group_consecutive_days
from app.services.auth_service import hash_password
from tests.test_absence_types import _setup

ERIKA = {"email": "erika@example.com", "password": "pw123456"}


def d(day: int) -> date:
    return date(2026, 11, day)


# --- group_consecutive_days -------------------------------------------------------------------------------------


def test_group_mo_mi_fr_gives_three_runs() -> None:
    assert group_consecutive_days([d(23), d(25), d(27)]) == [(d(23), d(23)), (d(25), d(25)), (d(27), d(27))]


def test_group_consecutive_days_form_one_run() -> None:
    assert group_consecutive_days([d(23), d(24), d(25)]) == [(d(23), d(25))]


def test_group_mixed_runs() -> None:
    assert group_consecutive_days([d(23), d(24), d(26), d(28), d(29)]) == [
        (d(23), d(24)), (d(26), d(26)), (d(28), d(29))
    ]


def test_group_sorts_and_removes_duplicates() -> None:
    assert group_consecutive_days([d(25), d(23), d(24), d(24)]) == [(d(23), d(25))]


def test_group_single_day_and_empty() -> None:
    assert group_consecutive_days([d(23)]) == [(d(23), d(23))]
    assert group_consecutive_days([]) == []


def test_group_across_month_and_year_boundary() -> None:
    assert group_consecutive_days([date(2026, 12, 31), date(2027, 1, 1)]) == [(date(2026, 12, 31), date(2027, 1, 1))]
    assert group_consecutive_days([date(2026, 11, 30), date(2026, 12, 1)]) == [(date(2026, 11, 30), date(2026, 12, 1))]


# --- Schema -----------------------------------------------------------------------------------------------------


def _request(**changes):
    data = {"employee_id": 1, "type": "VACATION", "dates": [d(23), d(25)]}
    data.update(changes)
    return data


def test_schema_accepts_valid_request() -> None:
    assert AbsenceDaysCreateRequest(**_request()).dates == [d(23), d(25)]


def test_schema_rejects_missing_type() -> None:
    import pytest
    with pytest.raises(ValueError):
        AbsenceDaysCreateRequest(**_request(type=None))


def test_schema_rejects_empty_and_duplicate_days() -> None:
    import pytest
    with pytest.raises(ValueError):
        AbsenceDaysCreateRequest(**_request(dates=[]))
    with pytest.raises(ValueError):
        AbsenceDaysCreateRequest(**_request(dates=[d(23), d(23)]))


def test_schema_rejects_span_over_a_year() -> None:
    import pytest
    with pytest.raises(ValueError):
        AbsenceDaysCreateRequest(**_request(dates=[date(2026, 1, 1), date(2027, 1, 2)]))


def test_schema_accepts_exactly_one_year_span() -> None:
    assert AbsenceDaysCreateRequest(**_request(dates=[date(2026, 1, 1), date(2026, 12, 31)]))


def test_schema_rejects_overlong_note() -> None:
    import pytest
    with pytest.raises(ValueError):
        AbsenceDaysCreateRequest(**_request(note="x" * 401))


# --- Endpunkt ---------------------------------------------------------------------------------------------------


async def _rows(db_session: AsyncSession, employee_id: int) -> list[Absence]:
    rows = (await db_session.execute(
        select(Absence).where(Absence.employee_id == employee_id).order_by(Absence.date_from)
    )).scalars().all()
    for row in rows:
        await db_session.refresh(row)
    return list(rows)


async def test_mo_mi_fr_creates_three_absences(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, headers = await _setup(db_session, client)
    response = await client.post(
        "/absences/days", headers=headers,
        json={"employee_id": employee.id, "type": "VACATION", "dates": ["2026-11-27", "2026-11-23", "2026-11-25"], "note": "Urlaub"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert [(a["date_from"], a["date_to"]) for a in body] == [
        ("2026-11-23", "2026-11-23"), ("2026-11-25", "2026-11-25"), ("2026-11-27", "2026-11-27")
    ]
    assert all(a["type"] == "VACATION" and a["note"] == "Urlaub" and a["half_day"] is False for a in body)
    assert len(await _rows(db_session, employee.id)) == 3


async def test_consecutive_days_become_one_absence(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, headers = await _setup(db_session, client)
    response = await client.post(
        "/absences/days", headers=headers,
        json={"employee_id": employee.id, "type": "SICK", "dates": ["2026-11-23", "2026-11-24", "2026-11-25"]},
    )
    assert response.status_code == 201, response.text
    assert [(a["date_from"], a["date_to"]) for a in response.json()] == [("2026-11-23", "2026-11-25")]


async def test_single_day_works(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, headers = await _setup(db_session, client)
    response = await client.post(
        "/absences/days", headers=headers, json={"employee_id": employee.id, "type": "VACATION", "dates": ["2026-11-23"]}
    )
    assert response.status_code == 201
    assert len(response.json()) == 1


async def test_vacation_counts_only_selected_days(client: AsyncClient, db_session: AsyncSession) -> None:
    """Kern des Wunsches: Mo/Mi/Fr gewählt, also 3 Urlaubstage und nicht 5 (Mo–Fr) der ganzen Woche."""
    employee, headers = await _setup(db_session, client)
    await client.post(
        "/absences/days", headers=headers,
        json={"employee_id": employee.id, "type": "VACATION", "dates": ["2026-11-23", "2026-11-25", "2026-11-27"]},
    )
    from app.services.leave_service import vacation_days_between
    assert await vacation_days_between(db_session, employee.id, d(23), d(29)) == 3.0


async def test_all_or_nothing_when_one_run_overlaps(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, headers = await _setup(db_session, client)
    employee_id = employee.id  # nach dem Rollback ist das Objekt verfallen
    first = await client.post(
        "/absences", headers=headers,
        json={"employee_id": employee.id, "type": "VACATION", "date_from": "2026-11-25", "date_to": "2026-11-25"},
    )
    assert first.status_code == 201
    response = await client.post(
        "/absences/days", headers=headers,
        json={"employee_id": employee.id, "type": "VACATION", "dates": ["2026-11-23", "2026-11-25", "2026-11-27"]},
    )
    assert response.status_code >= 400
    assert len(await _rows(db_session, employee_id)) == 1  # nur die schon vorhandene


async def test_unknown_employee_is_404(client: AsyncClient, db_session: AsyncSession) -> None:
    _, headers = await _setup(db_session, client)
    response = await client.post(
        "/absences/days", headers=headers, json={"employee_id": 9999, "type": "VACATION", "dates": ["2026-11-23"]}
    )
    assert response.status_code == 404


async def test_requires_login(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, _ = await _setup(db_session, client)
    response = await client.post(
        "/absences/days", json={"employee_id": employee.id, "type": "VACATION", "dates": ["2026-11-23"]}
    )
    assert response.status_code in (401, 403)


async def test_invalid_payload_is_422(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, headers = await _setup(db_session, client)
    for body in (
        {"employee_id": employee.id, "type": "VACATION", "dates": []},
        {"employee_id": employee.id, "type": "VACATION", "dates": ["2026-11-23", "2026-11-23"]},
        {"employee_id": employee.id, "dates": ["2026-11-23"]},
        {"employee_id": employee.id, "type": "VACATION", "dates": ["kein-datum"]},
    ):
        response = await client.post("/absences/days", headers=headers, json=body)
        assert response.status_code == 422, body
    assert await _rows(db_session, employee.id) == []


async def test_other_tenant_employee_is_not_reachable(client: AsyncClient, db_session: AsyncSession) -> None:
    _, headers = await _setup(db_session, client)
    from app.models import Tenant
    other = Tenant(name="Fremd", subdomain="fremd")
    db_session.add(other)
    await db_session.commit()
    await db_session.refresh(other)
    location = Location(tenant_id=other.id, name="X", timezone="UTC")
    db_session.add(location)
    await db_session.commit()
    await db_session.refresh(location)
    stranger = Employee(tenant_id=other.id, location_id=location.id, first_name="F", last_name="R", employee_number="Z1")
    db_session.add(stranger)
    await db_session.commit()
    await db_session.refresh(stranger)
    response = await client.post(
        "/absences/days", headers=headers, json={"employee_id": stranger.id, "type": "VACATION", "dates": ["2026-11-23"]}
    )
    assert response.status_code == 404


async def test_employee_may_request_for_themselves_but_not_others(client: AsyncClient, db_session: AsyncSession) -> None:
    employee, _ = await _setup(db_session, client)
    other = Employee(
        location_id=employee.location_id, first_name="Otto", last_name="Anders", employee_number="A2", active=True
    )
    db_session.add(other)
    await db_session.commit()
    await db_session.refresh(other)
    token = (await client.post("/auth/login", json=ERIKA)).json()["access_token"]
    own = await client.post(
        "/absences/days", headers={"Authorization": f"Bearer {token}"},
        json={"employee_id": employee.id, "type": "VACATION", "dates": ["2026-11-23", "2026-11-25"]},
    )
    assert own.status_code == 201, own.text
    foreign = await client.post(
        "/absences/days", headers={"Authorization": f"Bearer {token}"},
        json={"employee_id": other.id, "type": "VACATION", "dates": ["2026-11-23"]},
    )
    assert foreign.status_code == 403
