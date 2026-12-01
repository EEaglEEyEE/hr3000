/** Gesichtsprüfung am Tablet: Schalter (standardmäßig aus), Datenschutzhinweis, Schwelle mit Grenzen. */
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { settings } from '../../test/fixtures'
import { loginAs, mockApi, renderWithProviders, type ApiCall, type ApiInit } from '../../test/utils'
import { KioskFaceCard } from './KioskFaceCard'

function patches(calls: ApiCall[]) {
  return calls.filter((call) => call.method === 'PATCH').map((call) => call.init.body as Record<string, unknown>)
}

function setup(overrides: Record<string, unknown> = {}) {
  loginAs({ kind: 'hr', role: 'ADMIN' })
  const current = settings(overrides)
  const calls = mockApi({ 'PATCH /settings': (init: ApiInit) => ({ ...current, ...(init.body as object) }) })
  renderWithProviders(<KioskFaceCard settings={current} />)
  return calls
}

describe('Gesichtsprüfung am Tablet (Einstellungen)', () => {
  it('ist standardmäßig aus und blendet die Schwelle dann aus', () => {
    setup()
    expect(screen.getByRole('checkbox', { name: /Gesichtsprüfung erlauben/ })).not.toBeChecked()
    expect(screen.queryByLabelText(/Schwelle/)).not.toBeInTheDocument()
  })

  it('weist auf Biometrie, Freiwilligkeit und Mitbestimmung hin', () => {
    setup()
    const text = document.body.textContent ?? ''
    expect(text).toContain('Art. 9 DSGVO')
    expect(text).toContain('Datenschutz-Folgenabschätzung')
    expect(text).toContain('Betriebsrats')
    expect(text).toContain('niemand wird zur')
  })

  it('schaltet ein und speichert', async () => {
    const calls = setup()
    await userEvent.click(screen.getByRole('checkbox', { name: /Gesichtsprüfung erlauben/ }))
    await waitFor(() => expect(patches(calls)).toContainEqual(expect.objectContaining({ kiosk_face_enabled: true })))
    expect(await screen.findByText('Gespeichert.')).toBeInTheDocument()
  })

  it('zeigt bei eingeschalteter Funktion die Schwelle und speichert gültige Werte beim Verlassen des Felds', async () => {
    const calls = setup({ kiosk_face_enabled: true })
    const field = screen.getByLabelText(/Schwelle/)
    expect(field).toHaveValue('55')
    await userEvent.clear(field)
    await userEvent.type(field, '70')
    await userEvent.tab()
    await waitFor(() => expect(patches(calls)).toContainEqual(expect.objectContaining({ kiosk_face_threshold_percent: 70 })))
  })

  it('lehnt Werte außerhalb von 30–90 und Nicht-Zahlen ab, ohne zu speichern', async () => {
    const calls = setup({ kiosk_face_enabled: true })
    const field = screen.getByLabelText(/Schwelle/)
    for (const bad of ['29', '91', 'abc', '55,5', '']) {
      await userEvent.clear(field)
      if (bad) await userEvent.type(field, bad)
      await userEvent.tab()
      expect(await screen.findByText(/ganze Zahl von 30 bis 90/), bad).toBeInTheDocument()
    }
    expect(patches(calls)).toEqual([])
  })

  it('zeigt bei ungültiger Eingabe nicht mehr „Gespeichert.“ vom vorigen Speichern', async () => {
    setup({ kiosk_face_enabled: true })
    await userEvent.click(screen.getByRole('checkbox', { name: /Gesichtsprüfung erlauben/ }))
    expect(await screen.findByText('Gespeichert.')).toBeInTheDocument()
    const field = screen.getByLabelText(/Schwelle/)
    await userEvent.clear(field)
    await userEvent.type(field, '20')
    await userEvent.tab()
    expect(await screen.findByText(/ganze Zahl von 30 bis 90/)).toBeInTheDocument()
    expect(screen.queryByText('Gespeichert.')).not.toBeInTheDocument()
  })

  it('zeigt die Lebenderkennung nur bei eingeschalteter Funktion, Standard blinzeln', () => {
    setup()
    expect(screen.queryByRole('radiogroup', { name: 'Lebenderkennung' })).not.toBeInTheDocument()
  })

  it('wählt die Lebenderkennung und speichert sie', async () => {
    const calls = setup({ kiosk_face_enabled: true })
    expect(screen.getByRole('radio', { name: /Einmal blinzeln/ })).toBeChecked()
    await userEvent.click(screen.getByRole('radio', { name: /Blinzeln oder Kopf drehen/ }))
    await waitFor(() => expect(patches(calls)).toContainEqual(expect.objectContaining({ kiosk_face_liveness: 'BLINK_OR_TURN' })))
    await userEvent.click(screen.getByRole('radio', { name: /Keine Lebenderkennung/ }))
    await waitFor(() => expect(patches(calls)).toContainEqual(expect.objectContaining({ kiosk_face_liveness: 'OFF' })))
  })

  it('warnt deutlich, wenn die Lebenderkennung aus ist', () => {
    setup({ kiosk_face_enabled: true, kiosk_face_liveness: 'OFF' })
    expect(screen.getByRole('radio', { name: /Keine Lebenderkennung/ })).toBeChecked()
    expect(screen.getByText(/mit einem Foto für einen Kollegen stempeln/)).toBeInTheDocument()
  })

  it('warnt nicht, solange die Lebenderkennung an ist', () => {
    setup({ kiosk_face_enabled: true, kiosk_face_liveness: 'BLINK' })
    expect(screen.queryByText(/mit einem Foto für einen Kollegen stempeln/)).not.toBeInTheDocument()
  })

  it('speichert nichts, wenn die Schwelle unverändert bleibt', async () => {
    const calls = setup({ kiosk_face_enabled: true })
    await userEvent.click(screen.getByLabelText(/Schwelle/))
    await userEvent.tab()
    expect(patches(calls)).toEqual([])
  })
})
