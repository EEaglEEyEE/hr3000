/** „Flexibel ohne feste Tage“ mit Soll „Monatsstunden (fest)“ – am Mitarbeiter und in den Arbeitszeitmodellen. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { loginAs, mockApi, renderWithProviders, type ApiCall } from '../../test/utils'
import { WorkTimeProfilesPage } from '../../pages/WorkTimeProfilesPage'
import { WorkTimeModelTab } from './WorkTimeModelTab'

const flexMonthly = {
  employee_id: 7,
  configured: true,
  weekly_minutes: null,
  daily_minutes: null,
  weekdays: [],
  day_minutes: null,
  uneven: false,
  flexible: true,
  on_demand: false,
  monthly_cap_minutes: null,
  monthly_minutes: 6510,
  target_from_template: false,
  break_minutes: null,
  break_after_minutes: 0,
  break_start: null,
  break_end: null,
  break_from_template: false,
  shift_template_id: null,
  shift_template_name: null,
  shift_start: null,
  shift_end: null,
  core_time_mode: 'TENANT',
  core_time_start: null,
  core_time_end: null,
  core_time_days: null,
  flex_frame_mode: 'TENANT',
  flex_frame_start: null,
  flex_frame_end: null,
  late_tolerance_minutes: null,
  profile_id: null,
  profile_name: null,
  valid_from: '2026-11-01',
}

function lastBody(calls: ApiCall[], method: string) {
  return calls.filter((call) => call.method === method).at(-1)?.init.body as Record<string, unknown> | undefined
}

describe('Flexibel mit Monatsstunden am Mitarbeiter', () => {
  it('speichert ein flexibles Monatssoll ohne Arbeitstage', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = mockApi({
      'GET /employees/{employee_id}/work-time-model': { ...flexMonthly, configured: false, monthly_minutes: null, flexible: false },
      'GET /employees/{employee_id}/work-time-model/history': [],
      'PUT /employees/{employee_id}/work-time-model': flexMonthly,
    })
    renderWithProviders(<WorkTimeModelTab employeeId={7} canEdit />)

    await userEvent.click(await screen.findByRole('button', { name: 'Flexibel ohne feste Tage' }))
    await userEvent.click(screen.getByRole('button', { name: 'Monatsstunden (fest)' }))
    expect(screen.getByRole('button', { name: 'Monatsstunden (fest)' })).toHaveAttribute('aria-pressed', 'true')
    // keine Wochenstunden, keine Arbeitstage
    expect(screen.queryByLabelText('Wochenstunden (ungefähr)')).not.toBeInTheDocument()
    expect(screen.getByText(/jeder Monat hat genau diese Stunden/)).toBeInTheDocument()
    const save = screen.getByRole('button', { name: 'Speichern' })
    expect(save).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Monatsstunden'), '108,5')
    await userEvent.click(save)
    await waitFor(() => expect(lastBody(calls, 'PUT')).toMatchObject({ monthly_hours: 108.5, flexible: true, on_demand: false }))
    expect(lastBody(calls, 'PUT')).not.toHaveProperty('weekly_hours')
    expect(lastBody(calls, 'PUT')).not.toHaveProperty('weekdays')
  })

  it('lässt mehr als 260 Monatsstunden nicht zu', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi({
      'GET /employees/{employee_id}/work-time-model': { ...flexMonthly, configured: false, monthly_minutes: null, flexible: false },
      'GET /employees/{employee_id}/work-time-model/history': [],
    })
    renderWithProviders(<WorkTimeModelTab employeeId={7} canEdit />)
    await userEvent.click(await screen.findByRole('button', { name: 'Flexibel ohne feste Tage' }))
    await userEvent.click(screen.getByRole('button', { name: 'Monatsstunden (fest)' }))
    await userEvent.type(screen.getByLabelText('Monatsstunden'), '300')
    expect(screen.getByRole('button', { name: 'Speichern' })).toBeDisabled()
  })

  it('zeigt das gültige Modell und belegt das Formular vor', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi({
      'GET /employees/{employee_id}/work-time-model': flexMonthly,
      'GET /employees/{employee_id}/work-time-model/history': [{ ...flexMonthly, id: 3, valid_to: null }],
    })
    renderWithProviders(<WorkTimeModelTab employeeId={7} canEdit />)
    expect(await screen.findByText('108,5 Std.')).toBeInTheDocument()
    expect(screen.getByText(/abgerechnet wird je Kalendermonat, jeder Monat hat genau dieses Soll/)).toBeInTheDocument()
    expect(screen.getByText('108,5 h/Monat, flexibel ohne feste Tage')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByLabelText('Monatsstunden')).toHaveValue('108,5'))
    expect(screen.getByRole('button', { name: 'Flexibel ohne feste Tage' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Monatsstunden (fest)' })).toHaveAttribute('aria-pressed', 'true')
    // keine Wochentage-Kacheln wie beim festen Monatssoll
    expect(screen.queryByText('Arbeitstag')).not.toBeInTheDocument()
  })

  it('wechselt zurück auf Wochenstunden', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const calls = mockApi({
      'GET /employees/{employee_id}/work-time-model': flexMonthly,
      'GET /employees/{employee_id}/work-time-model/history': [],
      'PUT /employees/{employee_id}/work-time-model': flexMonthly,
    })
    renderWithProviders(<WorkTimeModelTab employeeId={7} canEdit />)
    await waitFor(() => expect(screen.getByLabelText('Monatsstunden')).toHaveValue('108,5'))
    await userEvent.click(screen.getByRole('button', { name: 'Wochenstunden' }))
    const weekly = screen.getByLabelText('Wochenstunden (ungefähr)')
    await userEvent.clear(weekly)
    await userEvent.type(weekly, '20')
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() => expect(lastBody(calls, 'PUT')).toMatchObject({ weekly_hours: 20, flexible: true }))
    expect(lastBody(calls, 'PUT')).not.toHaveProperty('monthly_hours')
  })
})

describe('Flexibel mit Monatsstunden als Arbeitszeitmodell', () => {
  it('legt ein Modell mit flexiblem Monatssoll an und zeigt es', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    const profile = { ...flexMonthly, id: 5, name: 'Aushilfe 108,5', archived: false, employee_count: 0, employees: [] }
    const calls = mockApi({ 'GET /work-time-profiles': [profile], 'POST /work-time-profiles': profile })
    renderWithProviders(<WorkTimeProfilesPage />)
    const card = await screen.findByRole('region', { name: 'Aushilfe 108,5' })
    expect(within(card).getByText(/108,5 h\/Monat, flexibel ohne feste Tage/)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: /Neues Arbeitszeitmodell/ }))
    await userEvent.type(screen.getByLabelText('Name'), 'Minijob Monat')
    await userEvent.click(screen.getByRole('button', { name: 'Flexibel ohne feste Tage' }))
    await userEvent.click(screen.getByRole('button', { name: 'Monatsstunden (fest)' }))
    await userEvent.type(screen.getByLabelText('Monatsstunden'), '43')
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }))
    await waitFor(() =>
      expect(calls.find((call) => call.method === 'POST')?.init.body).toMatchObject({
        name: 'Minijob Monat',
        monthly_hours: 43,
        flexible: true,
      }),
    )
  })
})
