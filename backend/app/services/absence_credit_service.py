"""Gutschrift je Abwesenheitstag bei flexiblen Arbeitszeitmodellen.

Ohne feste Tage schreibt BusyLess HR Feiertage und genehmigte Abwesenheiten automatisch an Mo–Fr gut (Wochensoll / 5
bzw. Monatssoll / Tage Mo–Fr des Monats, timesheet_service._resolve_flexible_day). Wer flexibel arbeitet, ist
aber oft nur an einzelnen Tagen eingeplant – HR kann daher je Abwesenheit festlegen, welche Tage mit wie vielen
Stunden zählen (Absence.credit_manual + AbsenceCreditDay):

- Festgelegt heißt: für JEDEN Tag der Abwesenheit gilt die Angabe, Tage ohne Eintrag zählen 0 – auch
  Wochenendtage lassen sich gutschreiben. Die automatische Gutschrift entfällt für diese Abwesenheit ganz.
- Nur an Tagen mit flexiblem Modell und nicht an Feiertagen (dort gilt die Feiertagsgutschrift).
- Nicht für unbezahlte Arten, Freizeitausgleich (beide ohne Gutschrift) und Stundenangaben (die schreiben
  genau ihre Dauer gut).
- Das Urlaubskonto zählt unverändert Tage (leave_service), die Gutschrift betrifft nur Ist/Saldo.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError
from app.models import UNPAID_CATEGORIES, Absence, AbsenceCreditDay, AbsenceType, Employee
from app.schemas.absence import MAX_CREDIT_DAYS
from app.services.shift_planning_service import resolve_effective_shift


def creditable(category: AbsenceType) -> bool:
    """Arten mit Gutschrift (unbezahlt und Freizeitausgleich schreiben nichts gut)."""
    return category not in UNPAID_CATEGORIES and category != AbsenceType.TIME_OFF_IN_LIEU


@dataclass
class ProposalDay:
    date: date
    flexible: bool
    holiday: bool
    automatic_minutes: int
    suggested_minutes: int


async def proposal(db: AsyncSession, employee: Employee, date_from: date, date_to: date, half_day: bool) -> list[ProposalDay]:
    """Tage des Zeitraums mit der automatischen Gutschrift – derselben Rechnung wie in
    timesheet_service._resolve_planned_day (halber Feiertag: halbe Gutschrift, halber Abwesenheitstag: die
    Hälfte)."""
    from app.services.timesheet_service import _half_holiday, _is_holiday, weekdays_in_month

    days: list[ProposalDay] = []
    current = date_from
    while current <= date_to:
        plan = await resolve_effective_shift(db, employee.id, current)
        if not plan.flexible:
            days.append(ProposalDay(current, False, False, 0, 0))
            current += timedelta(days=1)
            continue
        holiday = await _is_holiday(db, employee, current)
        factor = 0.5 if await _half_holiday(db, employee, current) is not None else 1.0
        if plan.flexible_monthly_minutes is not None:
            day_credit = plan.flexible_monthly_minutes / weekdays_in_month(current)
        else:
            day_credit = plan.flexible_weekly_minutes / 5
        full = round(day_credit * factor)
        portion = 0.5 if half_day else 1.0
        automatic = round(full * portion) if current.weekday() < 5 and not holiday else 0
        suggested = automatic or round(round(day_credit) * portion)
        days.append(ProposalDay(current, True, holiday, automatic, 0 if holiday else suggested))
        current += timedelta(days=1)
    return days


async def credit_days_of(db: AsyncSession, absence_ids: list[int]) -> dict[int, list[AbsenceCreditDay]]:
    if not absence_ids:
        return {}
    rows = (
        await db.execute(
            select(AbsenceCreditDay)
            .where(AbsenceCreditDay.absence_id.in_(absence_ids))
            .order_by(AbsenceCreditDay.absence_id, AbsenceCreditDay.date)
        )
    ).scalars().all()
    result: dict[int, list[AbsenceCreditDay]] = {}
    for row in rows:
        result.setdefault(row.absence_id, []).append(row)
    return result


async def delete_credit_days(db: AsyncSession, absence_id: int) -> None:
    await db.execute(delete(AbsenceCreditDay).where(AbsenceCreditDay.absence_id == absence_id))


async def reset_credit(db: AsyncSession, absence: Absence) -> None:
    """Zurück zur automatischen Gutschrift."""
    await delete_credit_days(db, absence.id)
    absence.credit_manual = False


async def fit_credit_to_absence(db: AsyncSession, absence: Absence) -> None:
    """Nach einer Änderung der Abwesenheit: Tage außerhalb des Zeitraums entfallen; passt die Art bzw. der
    Umfang nicht mehr (unbezahlt, Freizeitausgleich, Stundenangabe), gilt wieder die automatische Gutschrift."""
    if not absence.credit_manual:
        return
    if not creditable(absence.type) or absence.duration_minutes is not None:
        await reset_credit(db, absence)
        return
    await db.execute(
        delete(AbsenceCreditDay).where(
            AbsenceCreditDay.absence_id == absence.id,
            (AbsenceCreditDay.date < absence.date_from) | (AbsenceCreditDay.date > absence.date_to),
        )
    )


async def move_credit_days(db: AsyncSession, source: Absence, target: Absence) -> None:
    """Abwesenheit geteilt (z. B. Krankheit im Urlaub): die festgelegten Tage im Zeitraum des neuen Teils
    wandern mit, der neue Teil übernimmt die Einstellung."""
    target.credit_manual = source.credit_manual
    if not source.credit_manual:
        return
    await db.flush()
    await db.execute(
        update(AbsenceCreditDay)
        .where(
            AbsenceCreditDay.absence_id == source.id,
            AbsenceCreditDay.date >= target.date_from,
            AbsenceCreditDay.date <= target.date_to,
        )
        .values(absence_id=target.id)
    )


async def set_credit_days(
    db: AsyncSession, employee: Employee, absence: Absence, manual: bool, days: list[tuple[date, int]]
) -> None:
    """Gutschrift je Tag festlegen (ersetzt alle bisherigen Tage) bzw. wieder automatisch."""
    if not manual:
        await reset_credit(db, absence)
        return
    if not creditable(absence.type):
        raise AppError(400, "CREDIT_NOT_FOR_TYPE", "Diese Abwesenheitsart schreibt keine Zeit gut.")
    if absence.duration_minutes is not None:
        raise AppError(
            400, "CREDIT_NOT_FOR_HOURS", "Stundenangaben schreiben genau ihre Dauer gut – keine Gutschrift je Tag nötig."
        )
    if (absence.date_to - absence.date_from).days + 1 > MAX_CREDIT_DAYS:
        raise AppError(400, "CREDIT_RANGE_TOO_LONG", "Gutschrift je Tag geht für höchstens ein Jahr.")
    for day, _ in days:
        if not (absence.date_from <= day <= absence.date_to):
            raise AppError(400, "CREDIT_DAY_OUT_OF_RANGE", f"Der {day:%d.%m.%Y} liegt nicht in der Abwesenheit.")
    plan_days = {d.date: d for d in await proposal(db, employee, absence.date_from, absence.date_to, absence.half_day)}
    if not any(d.flexible for d in plan_days.values()):
        raise AppError(
            400, "CREDIT_NOT_FLEXIBLE", "Gutschrift je Tag gibt es nur für Tage mit flexiblem Arbeitszeitmodell."
        )
    for day, _ in days:
        if not plan_days[day].flexible:
            raise AppError(
                400, "CREDIT_DAY_NOT_FLEXIBLE", f"Am {day:%d.%m.%Y} gilt kein flexibles Arbeitszeitmodell."
            )
        if plan_days[day].holiday:
            raise AppError(400, "CREDIT_DAY_HOLIDAY", f"Am {day:%d.%m.%Y} ist Feiertag – es gilt die Feiertagsgutschrift.")
    await delete_credit_days(db, absence.id)
    for day, minutes in days:
        db.add(AbsenceCreditDay(absence_id=absence.id, date=day, minutes=minutes))
    absence.credit_manual = True
