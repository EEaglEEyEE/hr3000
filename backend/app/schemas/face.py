import math

from pydantic import BaseModel, Field, field_validator, model_validator

# Aktuelle Fassung des Einwilligungstextes (Kiosk-App zeigt ihn an). Bei inhaltlicher Änderung hochzählen:
# bestehende Einwilligungen bleiben gültig, neue Registrierungen tragen die neue Fassung.
CONSENT_VERSION = 1

MIN_DIMENSIONS = 64
MAX_DIMENSIONS = 512


class FaceVector(BaseModel):
    """Merkmalsvektor aus dem Tablet: Länge 64–512, endliche Zahlen, auf Länge 1 normiert."""

    embedding: list[float] = Field(min_length=MIN_DIMENSIONS, max_length=MAX_DIMENSIONS)
    # Kennung des Modells, das den Vektor erzeugt hat (z. B. "sface-2021dec")
    model_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,49}$")

    @field_validator("embedding")
    @classmethod
    def _finite_and_bounded(cls, value: list[float]) -> list[float]:
        if any(not math.isfinite(x) or abs(x) > 10 for x in value):
            raise ValueError("Ungültige Werte im Merkmalsvektor.")
        return value

    @model_validator(mode="after")
    def _normalized(self) -> "FaceVector":
        norm = math.sqrt(sum(x * x for x in self.embedding))
        if not 0.9 <= norm <= 1.1:
            raise ValueError("Merkmalsvektor ist nicht normiert.")
        return self


class FaceRegisterRequest(FaceVector):
    employee_id: int
    pin: str = Field(min_length=4, max_length=8, pattern=r"^\d+$")
    # Der Mitarbeiter hat dem Text zugestimmt (muss true sein) und kennt dessen Fassung
    consent: bool
    consent_version: int = Field(ge=1)

    @field_validator("consent")
    @classmethod
    def _must_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Ohne Einwilligung keine Gesichtsprüfung.")
        return value


class FaceVerifyRequest(FaceVector):
    employee_id: int


class FaceVerifyResponse(BaseModel):
    # Bewusst ohne Ähnlichkeitswert: sonst ließe sich ein fremdes Gesicht schrittweise annähern
    match: bool
    # Nur bei Treffer: kurz gültiger Nachweis, der beim Stempeln den PIN ersetzt (POST /punches, `face_proof`)
    proof: str | None = None


class FaceFallbackRequest(BaseModel):
    """Nach nicht bestandener Prüfung per PIN weiter (wird protokolliert)."""

    employee_id: int
    pin: str = Field(min_length=4, max_length=8, pattern=r"^\d+$")


class FaceRemoveRequest(BaseModel):
    employee_id: int
    pin: str = Field(min_length=4, max_length=8, pattern=r"^\d+$")


class FaceStatusResponse(BaseModel):
    registered: bool
    registered_at: str | None = None
    consent_version: int | None = None
    model_id: str | None = None
