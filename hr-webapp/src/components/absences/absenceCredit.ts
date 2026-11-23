import type { AbsenceCreditProposalDay } from '../../api/queries/absences'

/** Eingabe je Tag: angehakt (zählt) und Stunden als Text (deutsches Komma erlaubt). */
export interface CreditDayInput {
  checked: boolean
  hours: string
}

/** Stand der Gutschrift je Tag im Abwesenheitsdialog. `days` enthält nur bereits gesetzte bzw. geänderte
 * Tage – alle anderen zeigen den Vorschlag (siehe creditDayValue). */
export interface CreditState {
  manual: boolean
  days: Record<string, CreditDayInput>
  /** Festgelegt beim Öffnen: Tage ohne Eintrag sind dann nicht angehakt (zählen 0). */
  savedManual: boolean
}

/** Arten ohne Gutschrift: unbezahlt und Freizeitausgleich (wie im Backend, absence_credit_service). */
const NO_CREDIT_CATEGORIES = new Set(['UNPAID', 'PARENTAL_LEAVE', 'SHORT_TIME_WORK', 'UNEXCUSED', 'CARE_LEAVE', 'TIME_OFF_IN_LIEU'])

export function categoryHasCredit(category: string | undefined): boolean {
  return category !== undefined && !NO_CREDIT_CATEGORIES.has(category)
}

function hoursText(minutes: number): string {
  return String(Math.round((minutes / 60) * 100) / 100).replace('.', ',')
}

export function parseCreditHours(value: string): number {
  return value.trim() ? Number(value.replace(',', '.')) : 0
}

/** Anzeige eines Tages: gesetzter Wert, sonst Vorschlag (automatische Gutschrift). */
export function creditDayValue(state: CreditState, day: AbsenceCreditProposalDay): CreditDayInput {
  const current = state.days[day.date]
  if (current) return current
  return {
    checked: !state.savedManual && day.automatic_minutes > 0,
    hours: day.suggested_minutes > 0 ? hoursText(day.suggested_minutes) : '',
  }
}

export function editable(day: AbsenceCreditProposalDay): boolean {
  return day.flexible && !day.holiday
}

/** Gültig: jeder angehakte Tag hat 0 bis 16 Stunden. */
export function creditStateValid(state: CreditState, days: AbsenceCreditProposalDay[]): boolean {
  if (!state.manual) return true
  return days.filter(editable).every((day) => {
    const value = creditDayValue(state, day)
    if (!value.checked) return true
    const hours = parseCreditHours(value.hours)
    return Number.isFinite(hours) && hours >= 0 && hours <= 16
  })
}

/** Angehakte Tage für PUT /absences/{id}/credit-days. */
export function creditPayloadDays(state: CreditState, days: AbsenceCreditProposalDay[]): { date: string; minutes: number }[] {
  return days
    .filter(editable)
    .map((day) => ({ day, value: creditDayValue(state, day) }))
    .filter(({ value }) => value.checked)
    .map(({ day, value }) => ({ date: day.date, minutes: Math.round(parseCreditHours(value.hours) * 60) }))
}
