/** „Einzelne Tage auswählen“ im Abwesenheitsdialog: neue Abwesenheit nur für angehakte Tage. */
import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Absence } from '../../api/queries/absences'
import { ApiFailure, loginAs, mockApi, renderWithProviders, type ApiCall } from '../../test/utils'
import { AbsenceFormDialog } from './AbsenceFormDialog'

const VACATION = {
  id: 1, name: 'Urlaub', color: '#10b981', category: 'VACATION', requires_approval: false, employee_can_request: true,
  certificate_from_day: null, substitute_mode: 'NONE', active: true, sort_order: 0,
}

const created = { id: 11, employee_id: 5, type: 'VACATION', date_from: '2026-11-23', date_to: '2026-11-23' } as unknown as Absence

function routes(extra: Record<string, unknown> = {}) {
  return {
    'GET /absence-types': [VACATION],
    'GET /employees/{employee_id}/absence-credit-proposal': { available: false, days: [] },
    'POST /absences': () => created,
    'POST /absences/days': () => [created],
    ...extra,
  }
}

function postsTo(calls: ApiCall[], path: string) {
  return calls.filter((call) => call.method === 'POST' && call.path === path)
}

async function openWithRange(from: string, to: string, extra: Record<string, unknown> = {}, props: { selfService?: boolean } = {}) {
  const calls = mockApi(routes(extra))
  const onOpenChange = vi.fn()
  renderWithProviders(<AbsenceFormDialog open onOpenChange={onOpenChange} employeeId={5} {...props} />)
  await waitFor(() => expect(screen.getAllByRole('combobox')[0]).toHaveTextContent('Urlaub'))
  fireEvent.change(screen.getByLabelText('Von'), { target: { value: from } })
  fireEvent.change(screen.getByLabelText('Bis'), { target: { value: to } })
  return { calls, onOpenChange }
}

afterEach(() => vi.restoreAllMocks())

describe('Einzelne Tage auswählen', () => {
  it('trägt nur Mo, Mi, Fr ein: ein Aufruf mit den angehakten Tagen', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const { calls, onOpenChange } = await openWithRange('2026-11-23', '2026-11-28')
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Nur bestimmte Tage auswählen' }))

    // Voreinstellung: Mo–Fr angehakt, Samstag nicht
    expect(screen.getByRole('checkbox', { name: /Tag Mo\.? 23\.11\.2026/ })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: /Tag Sa\.? 28\.11\.2026/ })).not.toBeChecked()
    expect(screen.getByText('5 Tage ausgewählt.')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('checkbox', { name: /Tag Di\.? 24\.11\.2026/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /Tag Do\.? 26\.11\.2026/ }))
    expect(screen.getByText('3 Tage ausgewählt.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))

    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(postsTo(calls, '/absences')).toHaveLength(0)
    const [call] = postsTo(calls, '/absences/days')
    expect(call.init.body).toMatchObject({
      employee_id: 5,
      absence_type_id: 1,
      dates: ['2026-11-23', '2026-11-25', '2026-11-27'],
      split_vacation: false,
    })
  })

  it('kann auch einen Samstag mit eintragen', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const { calls, onOpenChange } = await openWithRange('2026-11-27', '2026-11-28')
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Nur bestimmte Tage auswählen' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /Tag Sa\.? 28\.11\.2026/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(postsTo(calls, '/absences/days')[0].init.body).toMatchObject({ dates: ['2026-11-27', '2026-11-28'] })
  })

  it('sendet die Notiz mit', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const { calls, onOpenChange } = await openWithRange('2026-11-23', '2026-11-25')
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Nur bestimmte Tage auswählen' }))
    await userEvent.type(screen.getByLabelText(/Notiz/), 'Aushilfe')
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(postsTo(calls, '/absences/days')[0].init.body).toMatchObject({ note: 'Aushilfe' })
  })

  it('sperrt Speichern, solange kein Tag angehakt ist', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    await openWithRange('2026-11-23', '2026-11-24')
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Nur bestimmte Tage auswählen' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /Tag Mo\.? 23\.11\.2026/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /Tag Di\.? 24\.11\.2026/ }))
    expect(screen.getByText('Kein Tag ausgewählt.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Speichern' })).toBeDisabled()
  })

  it('ohne Häkchen läuft das Anlegen wie bisher über einen Eintrag', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const { calls, onOpenChange } = await openWithRange('2026-11-23', '2026-11-27')
    await screen.findByRole('checkbox', { name: 'Nur bestimmte Tage auswählen' })
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(postsTo(calls, '/absences/days')).toHaveLength(0)
    expect(postsTo(calls, '/absences')[0].init.body).toMatchObject({ date_from: '2026-11-23', date_to: '2026-11-27' })
  })

  it('erscheint nicht bei einem einzelnen Tag', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    await openWithRange('2026-11-23', '2026-11-23')
    expect(screen.queryByText('Nur bestimmte Tage auswählen')).not.toBeInTheDocument()
  })

  it('erscheint nicht beim Bearbeiten', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi(routes())
    const absence = {
      id: 4, employee_id: 5, type: 'VACATION', absence_type_id: 1, date_from: '2026-11-23', date_to: '2026-11-27',
      half_day: false, duration_minutes: null, note: null, approval_status: 'APPROVED', credit_manual: false, credit_days: [],
    } as unknown as Absence
    renderWithProviders(<AbsenceFormDialog open onOpenChange={vi.fn()} employeeId={5} absence={absence} />)
    await waitFor(() => expect(screen.getAllByRole('combobox')[0]).toHaveTextContent('Urlaub'))
    expect(screen.queryByText('Nur bestimmte Tage auswählen')).not.toBeInTheDocument()
  })

  it('zeigt einen Fehler des Servers an und schließt nicht', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const { onOpenChange } = await openWithRange('2026-11-23', '2026-11-25', {
      'POST /absences/days': new ApiFailure(409, 'ABSENCE_OVERLAP', 'Es gibt schon eine Abwesenheit.'),
    })
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Nur bestimmte Tage auswählen' }))
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    expect(await screen.findByText('Es gibt schon eine Abwesenheit.')).toBeInTheDocument()
    expect(onOpenChange).not.toHaveBeenCalledWith(false)
  })

  it('erscheint nicht bei einem Zeitraum über ein Jahr', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    await openWithRange('2026-01-01', '2028-01-01')
    expect(screen.queryByText('Nur bestimmte Tage auswählen')).not.toBeInTheDocument()
  })
})
