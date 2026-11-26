import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { CalendarCheck, ChevronLeft, ChevronRight } from 'lucide-react'
import { useTimesheetQuery, useWeeklyBalanceQuery } from '../../api/queries/timesheets'
import { useAbsenceTypeMap } from '../../api/queries/absenceTypes'
import { dayCellClassName, dayCellStyle, dayCellTooltip } from '../../lib/dayCellStyle'
import { formatDate, formatMinutesAsHours, weekdayShortLabel } from '../../lib/format'
import { cn } from '../../lib/utils'
import { DayCellLegend } from '../shared/DayCellLegend'
import { AbsenceFormDialog } from '../absences/AbsenceFormDialog'
import { dragSelection, toggleDay } from '../absences/calendarSelection'
import { Button } from '../ui/button'

const WEEKDAY_HEADERS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function toIsoDate(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function monthRange(year: number, month: number) {
  const daysInMonth = new Date(year, month + 1, 0).getDate()
  const from = `${year}-${pad(month + 1)}-01`
  const to = `${year}-${pad(month + 1)}-${pad(daysInMonth)}`
  const firstWeekday = new Date(year, month, 1).getDay()
  const leadingOffset = (firstWeekday + 6) % 7 // Woche beginnt Montag
  return { daysInMonth, from, to, leadingOffset }
}

/** timeTracking=false (Mitarbeiter ohne Zeiterfassung): Arbeitstage neutral, keine Wochenspalte Soll/Ist/Saldo. */
export function CalendarTab({
  employeeId,
  timeTracking = true,
  absenceEntry = false,
}: {
  employeeId: number
  timeTracking?: boolean
  /** HR: Tage im Kalender anklicken bzw. ziehen und dafür eine Abwesenheit eintragen. */
  absenceEntry?: boolean
}) {
  const absenceTypes = useAbsenceTypeMap()
  const today = new Date()
  const [year, setYear] = useState(today.getFullYear())
  const [month, setMonth] = useState(today.getMonth())
  // Abwesenheit eintragen: Tage anklicken (Antippen) oder mit gedrückter Maus ziehen
  const [selectMode, setSelectMode] = useState(false)
  const [selected, setSelected] = useState<string[]>([])
  const [dialogOpen, setDialogOpen] = useState(false)
  const drag = useRef<{ anchor: string; base: string[]; add: boolean } | null>(null)
  const handledByPointer = useRef(false)

  useEffect(() => {
    const end = () => {
      drag.current = null
    }
    window.addEventListener('pointerup', end)
    window.addEventListener('pointercancel', end)
    return () => {
      window.removeEventListener('pointerup', end)
      window.removeEventListener('pointercancel', end)
    }
  }, [])

  function leaveSelectMode() {
    setSelectMode(false)
    setSelected([])
  }

  function onCellPointerDown(date: string, event: PointerEvent) {
    if (!selectMode || event.pointerType === 'touch' || event.button !== 0) return
    handledByPointer.current = true
    const add = !selected.includes(date)
    drag.current = { anchor: date, base: selected, add }
    setSelected(toggleDay(selected, date, add))
  }

  function onCellPointerEnter(date: string, event: PointerEvent) {
    const current = drag.current
    if (!current || event.buttons !== 1) return
    setSelected(dragSelection(current.base, current.anchor, date, current.add))
  }

  function onCellClick(date: string) {
    if (!selectMode) return
    if (handledByPointer.current) {
      handledByPointer.current = false
      return
    }
    setSelected(toggleDay(selected, date, !selected.includes(date)))
  }

  function onCellKeyDown(date: string, event: KeyboardEvent) {
    if (!selectMode || (event.key !== 'Enter' && event.key !== ' ')) return
    event.preventDefault()
    setSelected(toggleDay(selected, date, !selected.includes(date)))
  }

  const { daysInMonth, from, to, leadingOffset } = monthRange(year, month)
  const timesheetQuery = useTimesheetQuery(employeeId, from, to)
  const weeklyBalanceQuery = useWeeklyBalanceQuery(employeeId, from, to, timeTracking)
  const dayByDate = new Map((timesheetQuery.data ?? []).map((day) => [day.work_date, day]))
  const weekByStart = new Map((weeklyBalanceQuery.data ?? []).map((week) => [week.week_start, week]))

  function goToPreviousMonth() {
    if (month === 0) {
      setYear(year - 1)
      setMonth(11)
    } else {
      setMonth(month - 1)
    }
  }

  function goToNextMonth() {
    if (month === 11) {
      setYear(year + 1)
      setMonth(0)
    } else {
      setMonth(month + 1)
    }
  }

  // Wochenspalte Soll/Ist/Saldo nur mit Zeiterfassung
  const gridColumns = timeTracking ? 'grid-cols-[repeat(7,1fr)_7rem]' : 'grid-cols-7'

  const monthLabel = new Date(year, month, 1).toLocaleDateString('de-DE', {
    month: 'long',
    year: 'numeric',
  })

  const cells: Array<{ date: string; day: number } | null> = []
  for (let i = 0; i < leadingOffset; i++) cells.push(null)
  for (let day = 1; day <= daysInMonth; day++) {
    cells.push({ date: `${year}-${pad(month + 1)}-${pad(day)}`, day })
  }
  while (cells.length % 7 !== 0) cells.push(null)

  const firstCellDate = new Date(year, month, 1 - leadingOffset)
  const rows: Array<{ cells: typeof cells; weekStart: string }> = []
  for (let i = 0; i < cells.length; i += 7) {
    const weekStartDate = new Date(firstCellDate)
    weekStartDate.setDate(weekStartDate.getDate() + i)
    rows.push({ cells: cells.slice(i, i + 7), weekStart: toIsoDate(weekStartDate) })
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="outline" size="icon" onClick={goToPreviousMonth}>
          <ChevronLeft className="h-4 w-4" />
        </Button>
        <span className="w-40 text-center font-medium capitalize text-slate-900">{monthLabel}</span>
        <Button variant="outline" size="icon" onClick={goToNextMonth}>
          <ChevronRight className="h-4 w-4" />
        </Button>
        {absenceEntry && (
          <Button
            variant={selectMode ? 'default' : 'outline'}
            className="ml-auto"
            aria-pressed={selectMode}
            onClick={() => (selectMode ? leaveSelectMode() : setSelectMode(true))}
          >
            <CalendarCheck className="mr-2 h-4 w-4" />
            Tage für Abwesenheit wählen
          </Button>
        )}
      </div>
      {selectMode && (
        <p className="text-xs text-slate-500">
          Tage anklicken oder antippen, oder mit gedrückter Maustaste über mehrere Tage ziehen (Wochenenden werden
          beim Ziehen übersprungen, einzeln anklicken fügt sie hinzu). Ein weiterer Klick wählt einen Tag wieder ab.
        </p>
      )}

      {timesheetQuery.isLoading && <p className="text-slate-500">Lädt…</p>}
      {timesheetQuery.isError && <p className="text-red-600">Kalender konnte nicht geladen werden.</p>}

      <div className={cn('grid gap-1 text-center text-xs font-medium text-slate-500', gridColumns)}>
        {WEEKDAY_HEADERS.map((label) => (
          <div key={label}>{label}</div>
        ))}
        {timeTracking && <div>Woche</div>}
      </div>

      <div className="flex flex-col gap-1">
        {rows.map((row) => {
          const week = weekByStart.get(row.weekStart)
          return (
            <div key={row.weekStart} className={cn('grid gap-1', gridColumns)}>
              {row.cells.map((cell, index) => {
                if (!cell) return <div key={`empty-${row.weekStart}-${index}`} />
                const day = dayByDate.get(cell.date)
                const isSelected = selected.includes(cell.date)
                const label = `${weekdayShortLabel(cell.date)} ${formatDate(cell.date)}`
                return (
                  <div
                    key={cell.date}
                    title={dayCellTooltip(day, absenceTypes, { timeTracking })}
                    style={dayCellStyle(day, absenceTypes)}
                    {...(selectMode
                      ? {
                          role: 'button',
                          tabIndex: 0,
                          'aria-pressed': isSelected,
                          'aria-label': `Tag ${label}`,
                          onPointerDown: (event: PointerEvent) => onCellPointerDown(cell.date, event),
                          onPointerEnter: (event: PointerEvent) => onCellPointerEnter(cell.date, event),
                          onClick: () => onCellClick(cell.date),
                          onKeyDown: (event: KeyboardEvent) => onCellKeyDown(cell.date, event),
                        }
                      : {})}
                    className={cn(
                      'relative flex h-16 flex-col rounded-md p-1.5 text-sm',
                      dayCellClassName(day, absenceTypes),
                      selectMode && 'cursor-pointer select-none',
                      isSelected && 'ring-2 ring-slate-900 ring-offset-1',
                    )}
                  >
                    <span className="font-medium">{cell.day}</span>
                    {isSelected && (
                      <span className="absolute bottom-1 right-1 text-xs font-bold text-slate-900" aria-hidden="true">
                        ✓
                      </span>
                    )}
                    {day?.is_birthday && (
                      <span className="absolute right-1 top-1 text-xs" title="Geburtstag">
                        🎂
                      </span>
                    )}
                    {day?.exceeds_max_daily_minutes && (
                      <span
                        className="absolute left-1 top-1 text-xs"
                        title="Überschreitet die gesetzliche Höchstarbeitszeit von 10 Stunden pro Tag (§3 ArbZG)"
                      >
                        ⚠️
                      </span>
                    )}
                  </div>
                )
              })}
              {timeTracking && (
              <div
                className="flex h-16 flex-col justify-center rounded-md bg-slate-50 p-1.5 text-xs text-slate-600"
                title="Soll/Ist/Saldo dieser Kalenderwoche"
              >
                {week ? (
                  <>
                    <span>Soll {formatMinutesAsHours(week.target_minutes)}</span>
                    <span>Ist {formatMinutesAsHours(week.actual_minutes)}</span>
                    <span
                      className={cn(
                        'font-medium',
                        week.delta_minutes === null
                          ? undefined
                          : week.delta_minutes < 0
                            ? 'text-red-600'
                            : week.delta_minutes > 0
                              ? 'text-emerald-600'
                              : undefined,
                      )}
                    >
                      Saldo {formatMinutesAsHours(week.delta_minutes)}
                    </span>
                  </>
                ) : (
                  <span className="text-slate-400">–</span>
                )}
              </div>
              )}
            </div>
          )
        })}
      </div>

      {selectMode && (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-slate-200 bg-slate-50 p-2 text-sm">
          <span>
            {selected.length === 0
              ? 'Kein Tag ausgewählt.'
              : selected.length === 1
                ? '1 Tag ausgewählt.'
                : `${selected.length} Tage ausgewählt.`}
          </span>
          <Button className="ml-auto" disabled={selected.length === 0} onClick={() => setDialogOpen(true)}>
            Abwesenheit eintragen
          </Button>
          <Button variant="outline" disabled={selected.length === 0} onClick={() => setSelected([])}>
            Auswahl aufheben
          </Button>
        </div>
      )}

      <DayCellLegend timeTracking={timeTracking} />

      {absenceEntry && (
        <AbsenceFormDialog
          open={dialogOpen}
          onOpenChange={setDialogOpen}
          employeeId={employeeId}
          initialDays={selected}
          onSaved={leaveSelectMode}
        />
      )}
    </div>
  )
}
