/** Kalender des Mitarbeiters: Tage anklicken/ziehen und daraus eine Abwesenheit eintragen (nur HR). */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { loginAs, mockApi, renderWithProviders, type ApiCall } from '../../test/utils'
import { CalendarTab } from './CalendarTab'

const VACATION = {
  id: 1, name: 'Urlaub', color: '#10b981', category: 'VACATION', requires_approval: false, employee_can_request: true,
  certificate_from_day: null, substitute_mode: 'NONE', active: true, sort_order: 0,
}
const created = { id: 11, employee_id: 5, type: 'VACATION', date_from: '2026-11-23', date_to: '2026-11-23' }

function api() {
  return mockApi({
    'GET /employees/{employee_id}/timesheet': [],
    'GET /employees/{employee_id}/weekly-balance': [],
    'GET /absence-types': [VACATION],
    'GET /employees/{employee_id}/absence-credit-proposal': { available: false, days: [] },
    'POST /absences': () => created,
    'POST /absences/days': () => [created],
  })
}

const cell = (name: RegExp) => screen.getByRole('button', { name })
const mouse = { pointerType: 'mouse', button: 0, buttons: 1 }

async function startSelecting() {
  await userEvent.click(await screen.findByRole('button', { name: 'Tage für Abwesenheit wählen' }))
}

function posts(calls: ApiCall[], path: string) {
  return calls.filter((call) => call.method === 'POST' && call.path === path)
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-11-15T12:00:00'))
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('Kalender: Tage für eine Abwesenheit wählen', () => {
  it('bietet die Auswahl nur mit absenceEntry an', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} />)
    await screen.findByText('Woche')
    expect(screen.queryByRole('button', { name: 'Tage für Abwesenheit wählen' })).not.toBeInTheDocument()
  })

  it('Tage sind erst im Auswahlmodus klickbar', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await screen.findByRole('button', { name: 'Tage für Abwesenheit wählen' })
    expect(screen.queryByRole('button', { name: /Tag Mo\.? 23\.11\.2026/ })).not.toBeInTheDocument()
    await startSelecting()
    expect(cell(/Tag Mo\.? 23\.11\.2026/)).toHaveAttribute('aria-pressed', 'false')
  })

  it('Anklicken wählt einzelne Tage aus und wieder ab', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    expect(screen.getByText('Kein Tag ausgewählt.')).toBeInTheDocument()
    await userEvent.click(cell(/Tag Mo\.? 23\.11\.2026/))
    await userEvent.click(cell(/Tag Mi\.? 25\.11\.2026/))
    expect(screen.getByText('2 Tage ausgewählt.')).toBeInTheDocument()
    expect(cell(/Tag Mo\.? 23\.11\.2026/)).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(cell(/Tag Mo\.? 23\.11\.2026/))
    expect(screen.getByText('1 Tag ausgewählt.')).toBeInTheDocument()
    expect(cell(/Tag Mo\.? 23\.11\.2026/)).toHaveAttribute('aria-pressed', 'false')
  })

  it('Ziehen mit der Maus wählt einen Bereich ohne Wochenende', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    fireEvent.pointerDown(cell(/Tag Do\.? 26\.11\.2026/), mouse)
    fireEvent.pointerEnter(cell(/Tag Fr\.? 27\.11\.2026/), mouse)
    fireEvent.pointerEnter(cell(/Tag So\.? 29\.11\.2026/), mouse)
    fireEvent.pointerEnter(cell(/Tag Di\.? 1\.12\.2026|Tag Mo\.? 30\.11\.2026/), mouse)
    fireEvent.pointerUp(window)
    expect(cell(/Tag Do\.? 26\.11\.2026/)).toHaveAttribute('aria-pressed', 'true')
    expect(cell(/Tag Fr\.? 27\.11\.2026/)).toHaveAttribute('aria-pressed', 'true')
    expect(cell(/Tag Sa\.? 28\.11\.2026/)).toHaveAttribute('aria-pressed', 'false')
    expect(cell(/Tag So\.? 29\.11\.2026/)).toHaveAttribute('aria-pressed', 'false')
    expect(cell(/Tag Mo\.? 30\.11\.2026/)).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('3 Tage ausgewählt.')).toBeInTheDocument()
  })

  it('Ziehen ohne gedrückte Maustaste verändert nichts', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    fireEvent.pointerEnter(cell(/Tag Mo\.? 23\.11\.2026/), { pointerType: 'mouse', buttons: 0 })
    expect(screen.getByText('Kein Tag ausgewählt.')).toBeInTheDocument()
  })

  it('Tastatur: Enter wählt einen Tag', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    fireEvent.keyDown(cell(/Tag Mo\.? 23\.11\.2026/), { key: 'Enter' })
    expect(cell(/Tag Mo\.? 23\.11\.2026/)).toHaveAttribute('aria-pressed', 'true')
    fireEvent.keyDown(cell(/Tag Mo\.? 23\.11\.2026/), { key: ' ' })
    expect(cell(/Tag Mo\.? 23\.11\.2026/)).toHaveAttribute('aria-pressed', 'false')
  })

  it('„Auswahl aufheben“ leert die Auswahl, ohne den Modus zu verlassen', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    await userEvent.click(cell(/Tag Mo\.? 23\.11\.2026/))
    await userEvent.click(screen.getByRole('button', { name: 'Auswahl aufheben' }))
    expect(screen.getByText('Kein Tag ausgewählt.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Abwesenheit eintragen' })).toBeDisabled()
  })

  it('Mo, Mi, Fr: öffnet den Dialog mit genau diesen Tagen und legt sie in einem Zug an', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    for (const name of [/Tag Mo\.? 23\.11\.2026/, /Tag Mi\.? 25\.11\.2026/, /Tag Fr\.? 27\.11\.2026/]) {
      await userEvent.click(cell(name))
    }
    await userEvent.click(screen.getByRole('button', { name: 'Abwesenheit eintragen' }))

    const dialog = await screen.findByRole('dialog')
    await waitFor(() => expect(within(dialog).getAllByRole('combobox')[0]).toHaveTextContent('Urlaub'))
    expect(within(dialog).getByRole('checkbox', { name: 'Nur bestimmte Tage auswählen' })).toBeChecked()
    expect(within(dialog).getByRole('checkbox', { name: /Tag Mo\.? 23\.11\.2026/ })).toBeChecked()
    expect(within(dialog).getByRole('checkbox', { name: /Tag Di\.? 24\.11\.2026/ })).not.toBeChecked()
    expect(within(dialog).getByText('3 Tage ausgewählt.')).toBeInTheDocument()

    await userEvent.click(within(dialog).getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(posts(calls, '/absences/days')).toHaveLength(1))
    expect(posts(calls, '/absences/days')[0].init.body).toMatchObject({
      employee_id: 5,
      absence_type_id: 1,
      dates: ['2026-11-23', '2026-11-25', '2026-11-27'],
    })
    // nach dem Speichern ist der Auswahlmodus beendet
    await waitFor(() => expect(screen.queryByText('3 Tage ausgewählt.')).not.toBeInTheDocument())
    expect(screen.queryByRole('button', { name: 'Abwesenheit eintragen' })).not.toBeInTheDocument()
  })

  it('ein einzelner gewählter Tag läuft über das normale Anlegen', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    await userEvent.click(cell(/Tag Mo\.? 23\.11\.2026/))
    await userEvent.click(screen.getByRole('button', { name: 'Abwesenheit eintragen' }))
    const dialog = await screen.findByRole('dialog')
    await waitFor(() => expect(within(dialog).getAllByRole('combobox')[0]).toHaveTextContent('Urlaub'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(posts(calls, '/absences')).toHaveLength(1))
    expect(posts(calls, '/absences')[0].init.body).toMatchObject({ date_from: '2026-11-23', date_to: '2026-11-23' })
    expect(posts(calls, '/absences/days')).toHaveLength(0)
  })

  it('Abbrechen im Dialog behält die Auswahl', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    await userEvent.click(cell(/Tag Mo\.? 23\.11\.2026/))
    await userEvent.click(cell(/Tag Mi\.? 25\.11\.2026/))
    await userEvent.click(screen.getByRole('button', { name: 'Abwesenheit eintragen' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Abbrechen' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(screen.getByText('2 Tage ausgewählt.')).toBeInTheDocument()
  })

  it('Modus verlassen leert die Auswahl', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    api()
    renderWithProviders(<CalendarTab employeeId={5} absenceEntry />)
    await startSelecting()
    await userEvent.click(cell(/Tag Mo\.? 23\.11\.2026/))
    await userEvent.click(screen.getByRole('button', { name: 'Tage für Abwesenheit wählen' }))
    expect(screen.queryByRole('button', { name: /Tag Mo\.? 23\.11\.2026/ })).not.toBeInTheDocument()
    await startSelecting()
    expect(screen.getByText('Kein Tag ausgewählt.')).toBeInTheDocument()
  })
})
