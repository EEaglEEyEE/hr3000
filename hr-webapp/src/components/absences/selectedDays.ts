/** Hilfen für „Einzelne Tage auswählen“ im Abwesenheitsdialog (neue Abwesenheit nur für bestimmte Tage). */

/** Höchstens so viele Tage lassen sich auswählen (wie im Backend, MAX_SELECTED_DAYS). */
export const MAX_SELECTABLE_DAYS = 366

/** Alle Tage von `from` bis `to` (ISO-Datum, beide inklusive); leer bei falscher Reihenfolge oder zu langem Zeitraum. */
export function isoDaysBetween(from: string, to: string): string[] {
  if (!from || !to || from > to) return []
  const days: string[] = []
  const current = new Date(`${from}T00:00:00Z`)
  const end = new Date(`${to}T00:00:00Z`)
  while (current <= end) {
    if (days.length >= MAX_SELECTABLE_DAYS) return []
    days.push(current.toISOString().slice(0, 10))
    current.setUTCDate(current.getUTCDate() + 1)
  }
  return days
}

/** Voreinstellung eines Tages: Montag bis Freitag angehakt, Wochenende nicht. */
export function defaultPicked(isoDate: string): boolean {
  const weekday = new Date(`${isoDate}T00:00:00Z`).getUTCDay()
  return weekday >= 1 && weekday <= 5
}

/** Angehakte Tage: eigene Auswahl (`overrides`) vor der Voreinstellung. */
export function pickedDays(days: string[], overrides: Record<string, boolean>): string[] {
  return days.filter((day) => overrides[day] ?? defaultPicked(day))
}
