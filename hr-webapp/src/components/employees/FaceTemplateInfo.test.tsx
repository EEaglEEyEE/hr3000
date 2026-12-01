/** Gesichtsprüfung: Stand ansehen und Vorlage löschen (HR im Mitarbeiterformular, Mitarbeiter in „Mein Bereich“). */
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { ApiFailure, loginAs, mockApi, renderWithProviders } from '../../test/utils'
import { EmployeeFaceInfo, OwnFaceInfo } from './FaceTemplateInfo'

const REGISTERED = { registered: true, registered_at: '2026-11-30T08:15:00', consent_version: 1, model_id: 'sface-2021dec' }
const NOT_REGISTERED = { registered: false, registered_at: null, consent_version: null, model_id: null }

describe('EmployeeFaceInfo (HR)', () => {
  it('sagt, wenn nichts eingerichtet ist', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi({ 'GET /employees/{employee_id}/face': NOT_REGISTERED })
    renderWithProviders(<EmployeeFaceInfo employeeId={7} />)
    expect(await screen.findByText(/Keine Gesichtsprüfung eingerichtet/)).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('zeigt Datum und löscht erst nach Rückfrage', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    let current: typeof REGISTERED | typeof NOT_REGISTERED = REGISTERED
    const calls = mockApi({
      'GET /employees/{employee_id}/face': () => current,
      'DELETE /employees/{employee_id}/face': () => {
        current = NOT_REGISTERED
        return undefined
      },
    })
    renderWithProviders(<EmployeeFaceInfo employeeId={7} />)
    expect(await screen.findByText(/eingerichtet seit 30\.11\.2026/)).toBeInTheDocument()
    expect(screen.getByText(/kein Foto/)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Gesichtsprüfung löschen' }))
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false) // noch nichts gelöscht
    await userEvent.click(screen.getByRole('button', { name: 'Abbrechen' }))
    expect(screen.getByRole('button', { name: 'Gesichtsprüfung löschen' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Gesichtsprüfung löschen' }))
    await userEvent.click(screen.getByRole('button', { name: 'Ja, löschen' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'DELETE')?.init.params?.path).toEqual({ employee_id: 7 }))
    expect(await screen.findByText(/Keine Gesichtsprüfung eingerichtet/)).toBeInTheDocument()
  })

  it('zeigt einen Fehler, wenn das Löschen scheitert', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi({
      'GET /employees/{employee_id}/face': REGISTERED,
      'DELETE /employees/{employee_id}/face': new ApiFailure(500, 'X', 'kaputt'),
    })
    renderWithProviders(<EmployeeFaceInfo employeeId={7} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Gesichtsprüfung löschen' }))
    await userEvent.click(screen.getByRole('button', { name: 'Ja, löschen' }))
    expect(await screen.findByText('Löschen fehlgeschlagen.')).toBeInTheDocument()
  })

  it('zeigt nichts, wenn der Stand nicht geladen werden kann', async () => {
    loginAs({ kind: 'hr', role: 'ADMIN' })
    mockApi({ 'GET /employees/{employee_id}/face': new ApiFailure(403, 'FORBIDDEN', 'nein') })
    const { container } = renderWithProviders(<EmployeeFaceInfo employeeId={7} />)
    await waitFor(() => expect(container.textContent).not.toContain('Lädt'))
    expect(container.textContent).toBe('')
  })
})

describe('OwnFaceInfo (Mein Bereich)', () => {
  it('ist unsichtbar ohne Gesichtsprüfung', async () => {
    loginAs({ kind: 'employee', employeeId: 3 })
    mockApi({ 'GET /me/face': NOT_REGISTERED })
    const { container } = renderWithProviders(<OwnFaceInfo />)
    await waitFor(() => expect(container.textContent).toBe(''))
  })

  it('erlaubt den Widerruf nach Rückfrage', async () => {
    loginAs({ kind: 'employee', employeeId: 3 })
    let current: typeof REGISTERED | typeof NOT_REGISTERED = REGISTERED
    const calls = mockApi({
      'GET /me/face': () => current,
      'DELETE /me/face': () => {
        current = NOT_REGISTERED
        return undefined
      },
    })
    const { container } = renderWithProviders(<OwnFaceInfo />)
    expect(await screen.findByText('Gesichtsprüfung am Tablet')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Einwilligung widerrufen' }))
    await userEvent.click(screen.getByRole('button', { name: 'Ja, löschen' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/me/face')).toBe(true))
    await waitFor(() => expect(container.textContent).toBe(''))
  })
})
