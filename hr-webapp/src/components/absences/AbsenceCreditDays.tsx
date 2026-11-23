import type { AbsenceCreditProposalDay } from '../../api/queries/absences'
import { formatDate, formatHoursMinutes, weekdayShortLabel } from '../../lib/format'
import { Input } from '../ui/input'
import { creditDayValue, type CreditDayInput, type CreditState } from './absenceCredit'

/** „Gutschrift je Tag (flexibles Modell)“: HR hakt die Tage an, für die der Mitarbeiter eingeplant war, mit
 * Stunden je Tag. Ohne Häkchen bei „festlegen“ gilt die automatische Gutschrift (Mo–Fr). */
export function AbsenceCreditDays({
  days,
  state,
  onChange,
}: {
  days: AbsenceCreditProposalDay[]
  state: CreditState
  onChange: (state: CreditState) => void
}) {
  const automatic = days.find((day) => day.flexible && day.automatic_minutes > 0)?.automatic_minutes
  function setDay(day: AbsenceCreditProposalDay, change: Partial<CreditDayInput>) {
    onChange({ ...state, days: { ...state.days, [day.date]: { ...creditDayValue(state, day), ...change } } })
  }

  return (
    <fieldset className="flex flex-col gap-2 rounded-md border border-slate-200 p-3">
      <legend className="px-1 text-sm font-medium">Gutschrift je Tag (flexibles Modell)</legend>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={state.manual}
          onChange={(event) => onChange({ ...state, manual: event.target.checked })}
        />
        Gutschrift je Tag festlegen
      </label>
      {!state.manual ? (
        <p className="text-xs text-slate-500">
          Automatisch: Abwesenheitstage Mo–Fr zählen mit dem Tagesanteil des Solls
          {automatic ? ` (${formatHoursMinutes(automatic)} Std.)` : ''}, Wochenenden mit 0.
        </p>
      ) : (
        <>
          <p className="text-xs text-slate-500">
            Nur die angehakten Tage zählen – mit den eingetragenen Stunden, auch am Wochenende. Alle anderen Tage der
            Abwesenheit zählen 0. Das Urlaubskonto zählt weiter Werktage.
          </p>
          <ul className="flex max-h-64 flex-col gap-1 overflow-y-auto">
            {days.map((day) => {
              const value = creditDayValue(state, day)
              const label = `${weekdayShortLabel(day.date)} ${formatDate(day.date)}`
              const note = !day.flexible ? 'festes Modell – automatisch' : day.holiday ? 'Feiertag – Feiertagsgutschrift' : null
              return (
                <li key={day.date} className="flex flex-wrap items-center gap-2 text-sm">
                  <label className="flex w-36 items-center gap-2">
                    <input
                      type="checkbox"
                      aria-label={`Gutschrift ${label}`}
                      disabled={note !== null}
                      checked={note === null && value.checked}
                      onChange={(event) => setDay(day, { checked: event.target.checked })}
                    />
                    {label}
                  </label>
                  {note !== null ? (
                    <span className="text-xs text-slate-500">{note}</span>
                  ) : (
                    <>
                      <Input
                        aria-label={`Stunden ${label}`}
                        inputMode="decimal"
                        className="h-8 w-20"
                        disabled={!value.checked}
                        value={value.checked ? value.hours : ''}
                        placeholder="0"
                        onChange={(event) => setDay(day, { hours: event.target.value })}
                      />
                      <span className="text-xs text-slate-500">Std.</span>
                    </>
                  )}
                </li>
              )
            })}
          </ul>
        </>
      )}
    </fieldset>
  )
}
