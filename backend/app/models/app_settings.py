from datetime import date, time

from sqlalchemy import Boolean, Date, ForeignKey, Integer, Numeric, String, Text, Time, false, true
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AppSettings(Base):
    """Anwendungseinstellungen – genau eine Zeile pro Mandant, siehe
    app/services/settings_service.py get_or_create_settings."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), unique=True)
    require_pin_for_punch: Mapped[bool] = mapped_column(Boolean, default=False)
    # Siehe app/api/absences.py create_absence – ohne diese Einstellung wird
    # jede Absenz weiterhin direkt final (APPROVED) angelegt.
    # Bundesland-Kürzel (z.B. "BY"), siehe app/services/holiday_calendar.py –
    # Vorbelegung für den Feiertags-Import, falls dort kein Bundesland angegeben wird.
    default_bundesland: Mapped[str | None] = mapped_column(String(2), nullable=True)
    # Jahresurlaub (5-Tage-Woche) für alle, bei denen im Vertrag keiner steht; daraus wird der
    # Anspruch je Jahr berechnet (leave_service.computed_entitlement). 0 = nichts berechnen,
    # HR trägt den Anspruch je Jahr ein.
    default_annual_vacation_days: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    # Blendet Geburtstage im Mitarbeiter-Kalender ein (siehe
    # app/api/timesheets.py get_timesheet, TimesheetDay.is_birthday) – pro
    # Mitarbeiter über Employee.show_birthday_in_calendar wieder abschaltbar.
    show_birthdays_in_calendar: Mapped[bool] = mapped_column(Boolean, default=False)
    # Wirft-Datum der letzten "Zu klären"-Digest-Benachrichtigung (siehe
    # app/services/notification_service.py notify_open_days_digest) – es gibt
    # keinen echten Cron in dieser Umgebung, daher wird der Digest beim
    # nächsten Aufruf von GET /timesheet/open-days mitgeschickt, aber
    # höchstens einmal pro Kalendertag und Mandant.
    open_days_digest_sent_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Schichtplanung (Schichtvorlagen, Schichtplan-Kalender, Tagesausnahmen) ist
    # optional – ohne sie gilt nur das einfache Arbeitszeitmodell (Arbeitstage +
    # Wochenstunden pro Mitarbeiter), siehe app/api/work_time_model.py. Neue
    # Mandanten starten ohne Schichtplanung, Bestandsmandanten behalten sie
    # (Migration 0045 setzt dort true).
    shift_planning_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Ab diesem Tag führt der Mandant Überstundenkonten (früher nichts zählen, Altsalden per
    # Korrekturbuchung "Übertrag"). NULL = ab der ersten Stempelung je Mitarbeiter.
    balance_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # --- Standardwerte für neue Mitarbeiter (individualisierbar je Mandant) ---
    default_auto_break: Mapped[bool] = mapped_column(Boolean, default=True)
    default_show_birthday: Mapped[bool] = mapped_column(Boolean, default=True)
    # Arbeitszeitmodell für neue Mitarbeiter: Soll-Minuten Mo..So, kommagetrennt (NULL = keins)
    default_day_minutes: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # --- Regeln ---
    prorate_part_time_vacation: Mapped[bool] = mapped_column(Boolean, default=True)
    # Teilurlaub bei Ein-/Austritt im Jahr berechnen (§ 5 BUrlG). Neue Mandanten an, bestehende aus
    # (Migration 0098) – dort galt bisher immer der volle Jahresurlaub.
    prorate_partial_year_vacation: Mapped[bool] = mapped_column(Boolean, default=True)
    # § 17 BEEG: Urlaub je vollem Kalendermonat Elternzeit (Kategorie „Mutterschutz/Elternzeit“)
    # um 1/12 kürzen – Kann-Regel des Arbeitgebers, Standard aus.
    reduce_vacation_parental_leave: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Zusatzurlaub nach Betriebszugehörigkeit: "Jahre:Tage" durch Komma getrennt, z. B. "5:1,10:2" –
    # gilt ab dem Kalenderjahr, in dem die Jahre vollendet werden (leer = keiner).
    seniority_leave_rules: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Zwei-Faktor-Anmeldung verpflichtend für diese Gruppen, durch Komma getrennt: ADMIN, HR,
    # SUPERVISOR (Führungskraft), EMPLOYEE (Konten ohne Rolle); leer = für niemanden (Migration 0131)
    two_factor_roles: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Mitarbeiter sehen in „Mein Bereich“ das Organigramm (Standard aus; Admin/HR/Führungskräfte immer)
    org_chart_for_employees: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Eigene Berichte (Berichts-Builder) unter „Analysen“ für Verwaltungskonten (Standard aus)
    custom_reports_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Mitarbeiter sehen in „Mein Bereich“ den Teamkalender ihres Teams (Standard aus)
    team_calendar_for_employees: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Resturlaub automatisch ins Folgejahr übertragen (sonst trägt HR den Übertrag ein).
    vacation_carry_over_auto: Mapped[bool] = mapped_column(Boolean, default=False)
    # Höchstens so viele Tage übertragen (NULL = unbegrenzt).
    vacation_carry_over_max_days: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    # Übertragener Urlaub verfällt nach diesem Tag des Folgejahres ("MM-TT", z.B. "03-31"; NULL = kein Verfall).
    vacation_carry_over_expiry: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # Sonderfälle, die NICHT unter "Zu klären" erscheinen sollen (kommagetrennte DayFlags)
    # Neue Firmen: Hinweise "zu spät"/"zu früh" erst nach bewusstem Einschalten (Kernarbeitszeit).
    # Ebenso aus, bis bewusst eingeschaltet: "Wochensoll nicht erreicht" (flexibles Modell).
    disabled_day_flags: Mapped[str | None] = mapped_column(
        String(200), nullable=True, default="EARLY_LEAVE,LATE_ARRIVAL,WEEKLY_TARGET_MISSED"
    )
    # Wie lange nach dem "Kommen" ein "Gehen" am Folgetag noch zur Schicht gehört (Nachtschicht)
    max_shift_span_hours: Mapped[int] = mapped_column(Integer, default=16)
    # Arbeitstage mit Soll, an denen gar nicht gestempelt wurde, als "Stempelung fehlt" melden
    # (unter "Zu klären", im Monatsbericht samt Sperre für den Abschluss, im Lohn-Export). Aus: nur
    # unvollständig gestempelte Tage gelten als offen – das Soll zählt trotzdem (Minus im Konto).
    report_days_without_punches: Mapped[bool] = mapped_column(Boolean, default=True)
    # Tage von Mitarbeitern mit dem Modell "Flexibel ohne feste Tage" wie alle anderen melden
    # (unvollständig/widersprüchlich gestempelt, Sonderfälle). Aus: solche Tage gelten nie als offen –
    # weder unter "Zu klären" noch beim Monatsabschluss, im Monatsbericht oder im Lohn-Export; gemeldet
    # wird dann höchstens "Wochensoll nicht erreicht" (DayFlag.WEEKLY_TARGET_MISSED, eigener Schalter).
    report_flexible_days: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # "Wochensoll nicht erreicht" erst für Wochen melden, die an oder nach diesem Tag abgerechnet werden –
    # gesetzt beim Einschalten, sonst wäre die ganze Vergangenheit offen (NULL = ohne Grenze).
    weekly_target_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    # --- DATEV-LODAS-Export (siehe app/services/datev_export_service.py) ---
    datev_consultant_number: Mapped[str | None] = mapped_column(String(7), nullable=True)  # Beraternummer
    datev_client_number: Mapped[str | None] = mapped_column(String(5), nullable=True)  # Mandantennummer
    # Lohnarten je Zeitart stehen in wage_type_mappings (Seite „Lohnarten“)
    # --- Kernarbeitszeit / Gleitzeit (alles optional, Standard aus) ---
    # Kernzeit, in der Mitarbeiter anwesend sein sollen (z.B. 09:00–15:00); NULL = keine Kernzeit.
    core_time_start: Mapped[time | None] = mapped_column(Time, nullable=True)
    core_time_end: Mapped[time | None] = mapped_column(Time, nullable=True)
    # Kernzeit je Wochentag (z.B. freitags kürzer); NULL = jeden Tag core_time_start/-end.
    # Format siehe app/schemas/core_time.py.
    core_time_days: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Zu spät/zu früh (gegenüber Schicht bzw. Kernzeit) melden: über die Hinweise LATE_ARRIVAL /
    # EARLY_LEAVE in disabled_day_flags. Toleranz in Minuten.
    late_tolerance_minutes: Mapped[int] = mapped_column(Integer, default=5)
    # Pünktlichkeits-Hinweise (zu spät, zu früh, außerhalb Gleitzeit-Rahmen) erst ab diesem Tag –
    # gesetzt bei jeder Änderung der Regeln, damit nicht die ganze Vergangenheit "zu klären" ist.
    punctuality_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    # --- Pausen (Pausenregeln) ---
    # Pausenstaffel darf die gesetzliche Mindestpause (§ 4 ArbZG) nicht unterschreiten (Prüfung
    # beim Ändern der Staffel). Aus nur bei abweichender Regelung, z.B. Tarifvertrag nach § 7 ArbZG.
    legal_break_minimum: Mapped[bool] = mapped_column(Boolean, default=True)
    # Pausen genau nach § 4 rechnen (Schwelle nach Arbeitszeit ohne Pausen, Pausen erst ab 15 Min.)
    # bzw. Pausenabzug höchstens bis zur Schwelle – jeweils ab diesem Tag, leer = aus.
    break_precise_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    break_capped_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Gleitzeit-Rahmen (frühestes Kommen / spätestes Gehen); NULL = kein Rahmen
    flex_frame_start: Mapped[time | None] = mapped_column(Time, nullable=True)
    flex_frame_end: Mapped[time | None] = mapped_column(Time, nullable=True)
    # PIN zum Zurücksetzen eines Kiosk-Tablets (gehasht); ohne PIN ist kein Zurücksetzen möglich
    kiosk_admin_pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # RFID-Pflicht am Kiosk: Stempeln nur mit Chip/Karte (Aktion wählen, Chip vorhalten).
    rfid_required: Mapped[bool] = mapped_column(Boolean, default=False)
    # --- Kiosk-Anzeige ---
    # RFID/NFC-Chips am Tablet nutzen (Terminalmodus + Mitarbeiter per Chip öffnen). Aus = nur Kacheln.
    kiosk_rfid_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Mitarbeiter mit PIN dürfen ihren Chip am Tablet selbst registrieren (PIN + Chip vorhalten).
    kiosk_card_self_registration: Mapped[bool] = mapped_column(Boolean, default=True)
    # Mitarbeiter ohne PIN legen ihn beim ersten Stempeln am Tablet selbst fest (bei PIN-Pflicht).
    kiosk_pin_self_setup: Mapped[bool] = mapped_column(Boolean, default=True)
    # Gesichtsprüfung als zusätzliche Bestätigung am Tablet (freiwillig je Mitarbeiter, biometrisch – standardmäßig
    # aus). Schwelle in Prozent der Kosinus-Ähnlichkeit; nur der Server vergleicht.
    kiosk_face_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    kiosk_face_threshold_percent: Mapped[int] = mapped_column(Integer, default=55, server_default="55")
    # Lebenderkennung (gegen Fotos): BLINK = einmal blinzeln, BLINK_OR_TURN = blinzeln oder Kopf drehen (zufällig), OFF = keine
    kiosk_face_liveness: Mapped[str] = mapped_column(String(12), default="BLINK", server_default="BLINK")
    # Überstundenkonto/Resturlaub am Gemeinschafts-Tablet zeigen (Datenschutz: abschaltbar).
    kiosk_show_balance: Mapped[bool] = mapped_column(Boolean, default=True)
    kiosk_show_vacation: Mapped[bool] = mapped_column(Boolean, default=True)
    # Pausen-Buttons am Tablet (aus = Pausen nur über automatische Pausenregelung)
    kiosk_break_buttons: Mapped[bool] = mapped_column(Boolean, default=True)
    # Dienstgang-Buttons (Start/Ende) am Tablet und im Portal
    kiosk_errand_buttons: Mapped[bool] = mapped_column(Boolean, default=False)
    # Admin/HR warnen, wenn ein Tablet länger als eine Stunde keine Meldung schickt (Glocke und E-Mail),
    # siehe services/device_presence.py
    device_offline_alert: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # Mitarbeiter dürfen selbst Abwesenheiten/Urlaub beantragen (aus = nur HR/Teamleader tragen ein)
    absence_requests_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Vier-Augen-Prinzip: eigene Abwesenheiten werden nie selbst genehmigt (auch nicht von HR,
    # Admin oder Teamleader) – sie gehen als Antrag an jemand anderen. Aus = bisheriges Verhalten.
    absence_four_eyes: Mapped[bool] = mapped_column(Boolean, default=False)
    # Mitarbeiter sehen beim eigenen Antrag, wer in ihrer Abteilung gleichzeitig abwesend ist (nur Namen und
    # Zeitraum, keine Art). Genehmigende sehen es immer. Standard aus.
    absence_overlaps_for_employees: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Grenzen fürs Überstundenkonto in Stunden (leer = keine): Hinweis unter „Zu klären“ ab 90 % der
    # Obergrenze bzw. bei Unterschreiten der Untergrenze (negativ). Keine Kappung.
    overtime_limit_max_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overtime_limit_min_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Erinnerungen (Probezeit-, Befristungsende, Austritt, verfallender Urlaub) als Benachrichtigung
    # und E-Mail; Standard aus. reminders_sent_on: einmal pro Tag (services/reminder_service.py).
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    reminders_sent_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Seite „Lohnbuchhaltung“ (vorbereitende Lohnbuchhaltung mit Freigabe je Monat) – Standard aus.
    payroll_accounting_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Mitarbeiter dürfen über den Web-Login (Startseite) selbst stempeln – Standard aus.
    portal_punching_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Standort beim Stempeln im Web-Login prüfen (A18, Standard aus): Der Browser schickt die Position nur im
    # Moment des Stempelns, gespeichert wird nur innerhalb/außerhalb/unbekannt. Modus RECORD = nur vermerken,
    # BLOCK = außerhalb bzw. ohne Standortfreigabe nicht erlauben. Siehe services/punch_location_service.py.
    punch_location_check_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    punch_location_mode: Mapped[str] = mapped_column(String(10), default="RECORD", server_default="RECORD")
    # Zeiten selbst eintragen (Stundenzettel in „Mein Bereich“) – Standard aus. Mit Genehmigung (Standard)
    # zählen Einträge erst nach „Übernehmen“ unter „Zu klären“; rückwirkend höchstens so viele Tage
    # (0 = nur heute). Bewusst nur je Firma, nicht je Modell oder Mitarbeiter (Migration 0157).
    self_time_entry_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    self_time_entry_approval: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    self_time_entry_backdate_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7")
    # Projektzeiten: Kunden/Projekte, Zuordnung beim Selbst-Eintragen, Auswertung – Standard aus;
    # project_required = jede eingetragene Arbeitszeit braucht ein Projekt (Migration 0158).
    project_times_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    project_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Hinweisgebersystem (interne Meldestelle): öffentliche Meldeseite /hinweis und Menüpunkt
    # „Hinweise“ für die benannten Beauftragten, siehe app/services/whistle_service.py.
    whistleblowing_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Begrüßungs-/Hinweistext über den Kacheln
    kiosk_greeting: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Sortierung der Kacheln: LAST_NAME | FIRST_NAME
    kiosk_sort: Mapped[str] = mapped_column(String(10), default="LAST_NAME")
    # Darstellung am Tablet: DARK | LIGHT
    kiosk_theme: Mapped[str] = mapped_column(String(5), default="DARK")
    # Bildschirm nur in diesem Zeitfenster wach halten (Standort-Zeitzone); beide NULL = immer an.
    # von > bis = über Mitternacht. Mögliche Erweiterung: Wochentage (bewusst noch nicht, YAGNI).
    kiosk_screen_on_from: Mapped[time | None] = mapped_column(Time, nullable=True)
    kiosk_screen_on_until: Mapped[time | None] = mapped_column(Time, nullable=True)

    # Eigenes Firmenlogo (nur Anzeige in Web-App/Kiosk/Berichten, nicht als Favicon/App-Icon).
    logo_content_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # deferred: bis ~340 KB Base64 – nicht bei jedem Laden der Einstellungen mitlesen (z. B. Tablet-Abruf
    # alle 30 s); gelesen nur über settings_service.tenant_logo_data_url.
    logo_data: Mapped[str | None] = mapped_column(
        Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=True, deferred=True
    )
    # Eigener SMTP-Server des Mandanten für Benachrichtigungs- und Zugangsdaten-
    # Mails (siehe app/services/email_service.py). Ohne smtp_host gilt der
    # Plattform-SMTP aus den Umgebungsvariablen. Das Passwort wird nur
    # verschlüsselt gespeichert und nie ausgegeben (smtp_password_set).
    smtp_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_user: Mapped[str | None] = mapped_column(String(255), nullable=True)
    smtp_password_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    smtp_from: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # NONE | STARTTLS | SSL
    smtp_security: Mapped[str] = mapped_column(String(10), default="STARTTLS")
    # Mail-Benachrichtigungen (Urlaubsanträge, "Zu klären") zusätzlich zur Glocke.
    email_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    # Recruiting (Stellen, Karriereseite, Bewerbungen) – Standard aus (Migration 0154)
    recruiting_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Datenschutzhinweise für Bewerber: Text und/oder Link, auf der Karriereseite angezeigt
    recruiting_privacy_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    recruiting_privacy_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Löschfrist abgelehnter/zurückgezogener Bewerbungen in Monaten nach dem Abschluss
    recruiting_retention_months: Mapped[int] = mapped_column(Integer, default=6, server_default="6")
    # verlängerte Frist bei „Bewerbung für künftige Stellen aufbewahren“
    recruiting_talent_pool_months: Mapped[int] = mapped_column(Integer, default=12, server_default="12")

    @property
    def smtp_password_set(self) -> bool:
        return bool(self.smtp_password_encrypted)

    @property
    def kiosk_admin_pin_set(self) -> bool:
        return bool(self.kiosk_admin_pin_hash)
