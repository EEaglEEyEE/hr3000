import { formatDate, weekdayShortLabel } from '../../lib/format'
import { defaultPicked } from './selectedDays'

/** „Einzelne Tage auswählen“: bei mehreren Tagen nur die angehakten Tage eintragen (z. B. Mo, Mi, Fr einer
 * Woche) – in einem Zug statt je eine eigene Abwesenheit. Zusammenhängende Tage werden zu einem Eintrag. */
export function AbsenceSelectDays({
  enabled,
  onEnabledChange,
  days,
  overrides,
  onOverridesChange,
}: {
  enabled: boolean
  onEnabledChange: (enabled: boolean) => void
  days: string[]
  overrides: Record<string, boolean>
  onOverridesChange: (overrides: Record<string, boolean>) => void
}) {
  const picked = days.filter((day) => overrides[day] ?? defaultPicked(day)).length

  return (
    <fieldset className="flex flex-col gap-2 rounded-md border border-slate-200 p-3">
      <legend className="px-1 text-sm font-medium">Einzelne Tage</legend>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={enabled} onChange={(event) => onEnabledChange(event.target.checked)} />
        Nur bestimmte Tage auswählen
      </label>
      {!enabled ? (
        <p className="text-xs text-slate-500">Ohne Häkchen gilt die Abwesenheit für jeden Tag von „Von“ bis „Bis“.</p>
      ) : (
        <>
          <p className="text-xs text-slate-500">
            Nur die angehakten Tage werden eingetragen und gezählt. Aufeinanderfolgende Tage ergeben einen Eintrag,
            Lücken trennen sie – alles mit einem Klick auf „Speichern“.
          </p>
          <ul className="flex max-h-64 flex-col gap-1 overflow-y-auto">
            {days.map((day) => {
              const label = `${weekdayShortLabel(day)} ${formatDate(day)}`
              return (
                <li key={day}>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      aria-label={`Tag ${label}`}
                      checked={overrides[day] ?? defaultPicked(day)}
                      onChange={(event) => onOverridesChange({ ...overrides, [day]: event.target.checked })}
                    />
                    {label}
                  </label>
                </li>
              )
            })}
          </ul>
          <p className="text-xs text-slate-500">
            {picked === 0 ? 'Kein Tag ausgewählt.' : picked === 1 ? '1 Tag ausgewählt.' : `${picked} Tage ausgewählt.`}
          </p>
        </>
      )}
    </fieldset>
  )
}
