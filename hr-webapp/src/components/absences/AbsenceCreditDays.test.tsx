/** Gutschrift je Abwesenheitstag (flexibles Modell) im Abwesenheitsdialog – nur HR, nur flexible Modelle. */
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Absence } from '../../api/queries/absences'
import type { TimesheetDay } from '../../api/queries/timesheets'
import { dayCellTooltip } from '../../lib/dayCellStyle'
import { loginAs, mockApi, renderWithProviders, type ApiCall, type ApiInit } from '../../test/utils'
import { AbsenceFormDialog } from './AbsenceFormDialog'
import { creditDayValue, creditPayloadDays, creditStateValid, type CreditState } from './absenceCredit'

const VACATION = {
  id: 1, name: 'Urlaub', color: '#10b981', category: 'VACATION', requires_approval: false, employee_can_request: true,
  certificate_from_day: null, substitute_mode: 'NONE', active: true, sort_order: 0,
}
const UNPAID = { ...VACATION, id: 2, name: 'Unbezahlt', category: 'UNPAID' }

const day = (date: string, automatic: number, extra: Partial<{ flexible: boolean; holiday: boolean; suggested: number }> = {}) => ({
  date,
  flexible: extra.flexible ?? true,
  holiday: extra.holiday ?? false,
  automatic_minutes: automatic,
  suggested_minutes: extra.suggested ?? (automatic || 120),
})

// Fr 10.04.–Mo 13.04.2026: Freitag Feiertag, Wochenende 0, Montag 2 Std. automatisch
const PROPOSAL = {
  available: true,
  days: [day('2026-04-09', 120), day('2026-04-10', 0, { holiday: true, suggested: 0 }), day('2026-04-11', 0), day('2026-04-12', 0), day('2026-04-13', 120)],
}

const absence: Absence = {
  id: 4, employee_id: 5, type: 'VACATION', absence_type_id: 1, date_from: '2026-04-09', date_to: '2026-04-13', half_day: false,
  duration_minutes: null, created_by_account_id: 1, note: null, substitute_employee_id: null, certificate_document_id: null,
  substitute_name: null, approval_status: 'APPROVED', decided_by_account_id: null, decided_at: null, approval_step: 1,
  waiting_for: null, credit_manual: false, credit_days: [],
}

function routes(extra: Record<string, unknown> = {}) {
  return {
    'GET /absence-types': [VACATION, UNPAID],
    'GET /employees/{employee_id}/absence-credit-proposal': PROPOSAL,
    'PATCH /absences/{absence_id}': (init: ApiInit) => ({ ...absence, ...(init.body as object) }),
    'POST /absences': (init: ApiInit) => ({ ...absence, id: 11, ...(init.body as object) }),
    'PUT /absences/{absence_id}/credit-days': (init: ApiInit) => ({ ...absence, credit_manual: (init.body as { manual: boolean }).manual }),
    ...extra,
  }
}

function creditCall(calls: ApiCall[]) {
  return calls.filter((call) => call.method === 'PUT' && call.path === '/absences/{absence_id}/credit-days').at(-1)
}

afterEach(() => vi.restoreAllMocks())

describe('Gutschrift je Tag im Abwesenheitsdialog', () => {
  it('legt die Tage fest: angehakt mit Stunden, auch am Wochenende, Rest 0', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = mockApi(routes())
    const onOpenChange = vi.fn()
    renderWithProviders(<AbsenceFormDialog open onOpenChange={onOpenChange} employeeId={5} absence={absence} />)

    expect(await screen.findByText('Gutschrift je Tag (flexibles Modell)')).toBeInTheDocument()
    expect(screen.getByText(/Automatisch: Abwesenheitstage Mo–Fr zählen mit dem Tagesanteil des Solls \(2:00 Std\.\)/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Gutschrift je Tag festlegen' }))

    // Vorschlag: Werktage angehakt mit der automatischen Gutschrift, Wochenende nicht, Feiertag gesperrt
    const thursday = screen.getByRole('checkbox', { name: /Gutschrift Do\.? 9\.4\.2026/ })
    expect(thursday).toBeChecked()
    expect(screen.getByLabelText(/Stunden Do\.? 9\.4\.2026/)).toHaveValue('2')
    expect(screen.getByRole('checkbox', { name: /Gutschrift Sa\.? 11\.4\.2026/ })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: /Gutschrift Fr\.? 10\.4\.2026/ })).toBeDisabled()
    expect(screen.getByText('Feiertag – Feiertagsgutschrift')).toBeInTheDocument()

    await userEvent.click(thursday)
    await userEvent.click(screen.getByRole('checkbox', { name: /Gutschrift Sa\.? 11\.4\.2026/ }))
    const saturday = screen.getByLabelText(/Stunden Sa\.? 11\.4\.2026/)
    await userEvent.clear(saturday)
    await userEvent.type(saturday, '3,5')
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))

    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(calls.some((call) => call.method === 'PATCH')).toBe(true)
    expect(creditCall(calls)?.init.params).toMatchObject({ path: { absence_id: 4 } })
    expect(creditCall(calls)?.init.body).toEqual({
      manual: true,
      days: [
        { date: '2026-04-11', minutes: 210 },
        { date: '2026-04-13', minutes: 120 },
      ],
    })
  })

  it('zeigt festgelegte Tage und schaltet zurück auf automatisch', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = mockApi(
      routes({
        'PATCH /absences/{absence_id}': () => ({ ...absence, credit_manual: true, credit_days: [{ date: '2026-04-12', minutes: 90 }] }),
      }),
    )
    const manual = { ...absence, credit_manual: true, credit_days: [{ date: '2026-04-12', minutes: 90 }] }
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} absence={manual} />)

    expect(await screen.findByRole('checkbox', { name: 'Gutschrift je Tag festlegen' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: /Gutschrift So\.? 12\.4\.2026/ })).toBeChecked()
    expect(screen.getByLabelText(/Stunden So\.? 12\.4\.2026/)).toHaveValue('1,5')
    // bisher festgelegt: Tage ohne Eintrag sind nicht angehakt
    expect(screen.getByRole('checkbox', { name: /Gutschrift Mo\.? 13\.4\.2026/ })).not.toBeChecked()

    await userEvent.click(screen.getByRole('checkbox', { name: 'Gutschrift je Tag festlegen' }))
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(creditCall(calls)?.init.body).toEqual({ manual: false, days: [] }))
  })

  it('sendet nichts, wenn die Gutschrift automatisch bleibt', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = mockApi(routes())
    const onOpenChange = vi.fn()
    renderWithProviders(<AbsenceFormDialog open onOpenChange={onOpenChange} employeeId={5} absence={absence} />)
    await screen.findByText('Gutschrift je Tag (flexibles Modell)')
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(creditCall(calls)).toBeUndefined()
  })

  it('setzt die Gutschrift auch beim Anlegen (nach dem Speichern der Abwesenheit)', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = mockApi(routes())
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} />)
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Gutschrift je Tag festlegen' }))
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(creditCall(calls)).toBeDefined())
    expect(creditCall(calls)?.init.params).toMatchObject({ path: { absence_id: 11 } })
    expect(calls.findIndex((call) => call.method === 'POST')).toBeLessThan(calls.indexOf(creditCall(calls)!))
  })

  it('sperrt Speichern bei unsinnigen Stunden', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi(routes())
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} absence={absence} />)
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Gutschrift je Tag festlegen' }))
    const thursday = screen.getByLabelText(/Stunden Do\.? 9\.4\.2026/)
    await userEvent.clear(thursday)
    await userEvent.type(thursday, '17')
    expect(screen.getByRole('button', { name: 'Speichern' })).toBeDisabled()
    await userEvent.clear(thursday)
    await userEvent.type(thursday, 'acht')
    expect(screen.getByRole('button', { name: 'Speichern' })).toBeDisabled()
    await userEvent.clear(thursday)
    await userEvent.type(thursday, '8')
    expect(screen.getByRole('button', { name: 'Speichern' })).toBeEnabled()
  })

  it('zeigt Tage mit festem Modell gesperrt', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi(routes({
      'GET /employees/{employee_id}/absence-credit-proposal': { available: true, days: [day('2026-04-09', 120), day('2026-04-13', 0, { flexible: false })] },
    }))
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} absence={absence} />)
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Gutschrift je Tag festlegen' }))
    expect(screen.getByRole('checkbox', { name: /Gutschrift Mo\.? 13\.4\.2026/ })).toBeDisabled()
    expect(screen.getByText('festes Modell – automatisch')).toBeInTheDocument()
  })

  it('erscheint nicht bei festem Modell', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi(routes({ 'GET /employees/{employee_id}/absence-credit-proposal': { available: false, days: [day('2026-04-09', 0, { flexible: false })] } }))
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} absence={absence} />)
    await waitFor(() => expect(screen.getAllByRole('combobox')[0]).toHaveTextContent('Urlaub'))
    expect(screen.queryByText('Gutschrift je Tag (flexibles Modell)')).not.toBeInTheDocument()
  })

  it('erscheint nicht für Arten ohne Gutschrift', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = mockApi(routes())
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} absence={{ ...absence, type: 'UNPAID', absence_type_id: 2 }} />)
    await waitFor(() => expect(screen.getAllByRole('combobox')[0]).toHaveTextContent('Unbezahlt'))
    expect(screen.queryByText('Gutschrift je Tag (flexibles Modell)')).not.toBeInTheDocument()
    expect(calls.some((call) => call.path === '/employees/{employee_id}/absence-credit-proposal')).toBe(false)
  })

  it('erscheint nicht im eigenen Antrag der Mitarbeiter', async () => {
    loginAs({ kind: 'employee', employeeId: 5 })
    const calls = mockApi(routes())
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} selfService />)
    await waitFor(() => expect(screen.getAllByRole('combobox')[0]).toHaveTextContent('Urlaub'))
    expect(screen.queryByText('Gutschrift je Tag (flexibles Modell)')).not.toBeInTheDocument()
    expect(calls.some((call) => call.path === '/employees/{employee_id}/absence-credit-proposal')).toBe(false)
  })
})

describe('Gutschrift je Tag: Hilfsfunktionen', () => {
  const days = PROPOSAL.days
  const state = (extra: Partial<CreditState> = {}): CreditState => ({ manual: true, days: {}, savedManual: false, ...extra })

  it('schlägt die automatische Gutschrift vor', () => {
    expect(creditDayValue(state(), days[0])).toEqual({ checked: true, hours: '2' })
    expect(creditDayValue(state(), days[2])).toEqual({ checked: false, hours: '2' })
    expect(creditDayValue(state({ savedManual: true }), days[0])).toEqual({ checked: false, hours: '2' })
  })

  it('sendet nur angehakte, änderbare Tage in Minuten', () => {
    const value = state({ days: { '2026-04-10': { checked: true, hours: '8' }, '2026-04-11': { checked: true, hours: '1,25' } } })
    expect(creditPayloadDays(value, days)).toEqual([
      { date: '2026-04-09', minutes: 120 },
      { date: '2026-04-11', minutes: 75 },
      { date: '2026-04-13', minutes: 120 },
    ])
  })

  it('prüft die Stunden nur bei festgelegter Gutschrift', () => {
    const bad = { '2026-04-09': { checked: true, hours: '-1' } }
    expect(creditStateValid(state({ days: bad }), days)).toBe(false)
    expect(creditStateValid(state({ manual: false, days: bad }), days)).toBe(true)
    expect(creditStateValid(state({ days: { '2026-04-09': { checked: false, hours: 'x' } } }), days)).toBe(true)
  })
})

describe('Kalender-Tooltip', () => {
  const base: TimesheetDay = {
    work_date: '2026-04-09', target_minutes: null, actual_minutes: 296, status: 'ABSENCE', absence_type: 'VACATION',
    absence_type_id: null, absence_label: null, is_birthday: false, exceeds_max_daily_minutes: false, flags: [], reviewed: false,
  }

  it('zeigt die Gutschrift an Abwesenheitstagen flexibler Modelle', () => {
    expect(dayCellTooltip({ ...base })).toBe('Urlaub · Gutschrift 4:56 Std.')
  })

  it('zeigt keine Gutschrift bei 0 oder festem Modell', () => {
    expect(dayCellTooltip({ ...base, actual_minutes: 0 })).toBe('Urlaub')
    expect(dayCellTooltip({ ...base, target_minutes: 480, actual_minutes: 480 })).toBe('Urlaub')
  })
})
