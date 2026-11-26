/** Tagesauswahl im Mitarbeiter-Kalender (Anklicken und Ziehen), um daraus eine Abwesenheit einzutragen. */
import { isoDaysBetween } from './selectedDays'

/** Samstag oder Sonntag (ISO-Datum). */
export function isWeekend(isoDate: string): boolean {
  const weekday = new Date(`${isoDate}T00:00:00Z`).getUTCDay()
  return weekday === 0 || weekday === 6
}

/** Tag aufnehmen (`add`) oder entfernen; Ergebnis aufsteigend sortiert und ohne Doppelte. */
export function toggleDay(selected: string[], date: string, add: boolean): string[] {
  const rest = selected.filter((day) => day !== date)
  return add ? [...rest, date].sort() : rest
}

/**
 * Ziehen von `anchor` bis `current` über den Stand `base` vor dem Ziehen: alle Tage dazwischen kommen hinzu
 * (`add`) bzw. fallen weg. Wochenenden zwischen den Endpunkten werden übersprungen; der Starttag zählt immer,
 * auch am Wochenende. Die Richtung des Ziehens ist egal.
 */
export function dragSelection(base: string[], anchor: string, current: string, add: boolean): string[] {
  const [from, to] = anchor <= current ? [anchor, current] : [current, anchor]
  const range = isoDaysBetween(from, to).filter((day) => day === anchor || !isWeekend(day))
  const rest = base.filter((day) => !range.includes(day))
  return add ? [...rest, ...range].sort() : rest
}
