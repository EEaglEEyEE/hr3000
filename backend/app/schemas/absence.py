from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.absence import AbsenceApprovalStatus, AbsenceType


class AbsenceCreateRequest(BaseModel):
    employee_id: int
    # Abwesenheitsart des Mandanten; alternativ (ältere Clients) nur die Kategorie.
    absence_type_id: int | None = None
    type: AbsenceType | None = None
    date_from: date
    date_to: date
    # Nur ein halber Tag (nur möglich, wenn date_from == date_to)
    half_day: bool = False
    # Genaue Dauer in Minuten (nur einzelner Tag, nicht zusammen mit half_day), max. 16 Std.
    duration_minutes: int | None = Field(default=None, ge=1, le=960)
    note: str | None = Field(default=None, max_length=400)
    # Vertretung (Mitarbeiter-ID), siehe AbsenceTypeDefinition.substitute_mode
    substitute_employee_id: int | None = Field(default=None, ge=1)
    # Krankheit während eines Urlaubs (§ 9 BUrlG): die betroffenen Urlaubstage zurückgeben, d.h.
    # den Urlaub um die Krankheitstage kürzen bzw. aufteilen. Ohne diese Angabe -> 409.
    split_vacation: bool = False

    @model_validator(mode="after")
    def _type_given(self) -> "AbsenceCreateRequest":
        if self.absence_type_id is None and self.type is None:
            raise ValueError("Bitte eine Abwesenheitsart angeben.")
        if (self.half_day or self.duration_minutes is not None) and self.date_from != self.date_to:
            raise ValueError("Halbe Tage und Stundenangaben sind nur für einen einzelnen Tag möglich.")
        if self.half_day and self.duration_minutes is not None:
            raise ValueError("Bitte entweder halber Tag oder Stunden angeben.")
        return self


MAX_SELECTED_DAYS = 366


def group_consecutive_days(days: list[date]) -> list[tuple[date, date]]:
    """Aufsteigende, eindeutige Tage zu zusammenhängenden Folgen (von, bis) zusammenfassen."""
    runs: list[tuple[date, date]] = []
    for day in sorted(set(days)):
        if runs and (day - runs[-1][1]).days == 1:
            runs[-1] = (runs[-1][0], day)
        else:
            runs.append((day, day))
    return runs


class AbsenceDaysCreateRequest(BaseModel):
    """Abwesenheit für einzelne, ausgewählte ganze Tage (Mo, Mi, Fr …) in einem Zug anlegen."""

    employee_id: int
    absence_type_id: int | None = None
    type: AbsenceType | None = None
    dates: list[date] = Field(min_length=1, max_length=MAX_SELECTED_DAYS)
    note: str | None = Field(default=None, max_length=400)
    substitute_employee_id: int | None = Field(default=None, ge=1)
    split_vacation: bool = False

    @model_validator(mode="after")
    def _valid(self) -> "AbsenceDaysCreateRequest":
        if self.absence_type_id is None and self.type is None:
            raise ValueError("Bitte eine Abwesenheitsart angeben.")
        if len(set(self.dates)) != len(self.dates):
            raise ValueError("Jeder Tag darf nur einmal vorkommen.")
        if (max(self.dates) - min(self.dates)).days + 1 > MAX_SELECTED_DAYS:
            raise ValueError("Die ausgewählten Tage dürfen höchstens ein Jahr umfassen.")
        return self


class AbsenceUpdateRequest(BaseModel):
    absence_type_id: int | None = None
    type: AbsenceType | None = None
    date_from: date | None = None
    date_to: date | None = None
    half_day: bool | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=960)
    # Stundenangabe entfernen (wieder ganzer Tag)
    clear_duration: bool = False
    note: str | None = Field(default=None, max_length=400)
    substitute_employee_id: int | None = Field(default=None, ge=1)
    # Vertretung entfernen
    clear_substitute: bool = False
    split_vacation: bool = False

    @model_validator(mode="after")
    def _substitute_or_clear(self) -> "AbsenceUpdateRequest":
        if self.clear_substitute and self.substitute_employee_id is not None:
            raise ValueError("Bitte entweder eine Vertretung angeben oder sie entfernen.")
        return self


class TeamOverlap(BaseModel):
    """Abwesenheit einer anderen Person aus derselben Abteilung im gefragten Zeitraum."""

    employee_id: int
    name: str
    date_from: date
    date_to: date
    half_day: bool = False
    pending: bool
    # Art nur für Genehmigende (Mitarbeiter sehen nur, dass jemand fehlt)
    type_name: str | None = None


class SubstituteCandidate(BaseModel):
    id: int
    first_name: str
    last_name: str


class AbsenceDecideRequest(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


# Gutschrift je Abwesenheitstag (flexible Modelle): höchstens 16 Std. je Tag (wie Stundenangaben) und
# höchstens ein Jahr an Tagen.
MAX_CREDIT_MINUTES = 960
MAX_CREDIT_DAYS = 366


class AbsenceCreditDay(BaseModel):
    """Von HR festgelegte Gutschrift einer Abwesenheit an einem Tag."""

    model_config = ConfigDict(from_attributes=True)

    date: date
    minutes: int = Field(ge=0, le=MAX_CREDIT_MINUTES)


class AbsenceCreditDaysRequest(BaseModel):
    """Gutschrift je Tag festlegen (manual=True: genau die angegebenen Tage zählen, alle anderen Tage der
    Abwesenheit 0) oder wieder der automatischen Gutschrift überlassen (manual=False, days leer)."""

    manual: bool
    days: list[AbsenceCreditDay] = Field(default_factory=list, max_length=MAX_CREDIT_DAYS)

    @field_validator("days")
    @classmethod
    def _unique(cls, value: list[AbsenceCreditDay]) -> list[AbsenceCreditDay]:
        if len({day.date for day in value}) != len(value):
            raise ValueError("Jeder Tag darf nur einmal vorkommen.")
        return sorted(value, key=lambda day: day.date)

    @model_validator(mode="after")
    def _days_only_manual(self) -> "AbsenceCreditDaysRequest":
        if not self.manual and self.days:
            raise ValueError("Tage gibt es nur mit „Gutschrift je Tag festlegen“.")
        return self


class AbsenceCreditProposalDay(BaseModel):
    """Ein Tag im Zeitraum mit der automatischen Gutschrift (Vorschlag für die Gutschrift je Tag)."""

    date: date
    # Flexibles Modell an diesem Tag (nur dann lässt sich die Gutschrift festlegen)
    flexible: bool
    # Feiertag: es gilt die Feiertagsgutschrift, der Tag lässt sich nicht festlegen
    holiday: bool
    # Automatische Gutschrift dieses Tages (Wochenende 0)
    automatic_minutes: int
    # Vorschlag beim Anhaken (Wochenende: Gutschrift eines Werktags)
    suggested_minutes: int


class AbsenceCreditProposalResponse(BaseModel):
    # True = mindestens ein Tag im Zeitraum hat ein flexibles Modell
    available: bool
    days: list[AbsenceCreditProposalDay]


class AbsenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    employee_id: int
    type: AbsenceType
    absence_type_id: int | None = None
    date_from: date
    date_to: date
    half_day: bool = False
    duration_minutes: int | None = None
    created_by_account_id: int | None
    note: str | None
    substitute_employee_id: int | None = None
    certificate_document_id: int | None = None
    # Name der Vertretung (vom Endpunkt ergänzt, damit auch Mitarbeiter ihn sehen)
    substitute_name: str | None = None
    approval_status: AbsenceApprovalStatus
    decided_by_account_id: int | None
    decided_at: datetime | None
    # Genehmigungskette: aktueller Schritt und bei wem der offene Antrag liegt
    approval_step: int = 1
    waiting_for: str | None = None
    # Gutschrift je Tag von HR festgelegt (flexible Modelle): dann zählen nur credit_days, sonst automatisch
    credit_manual: bool = False
    credit_days: list[AbsenceCreditDay] = Field(default_factory=list)


class PendingAbsenceResponse(AbsenceResponse):
    """Offener Antrag mit dem, was zur Entscheidung gebraucht wird."""

    team_overlaps: list[TeamOverlap] = Field(default_factory=list)
    # Resturlaub im Jahr des Antragsbeginns (nur bei Urlaub)
    remaining_vacation_days: float | None = None
