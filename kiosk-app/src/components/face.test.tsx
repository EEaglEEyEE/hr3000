/** Gesichtsprüfung am Tablet: Einwilligung, Zwischenbilder, Schaltfläche an der Stempelseite. */
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Employee } from '../api'
import { FaceConsent } from './FaceConsent'
import { FaceRemoveConfirm } from './FaceRemoveConfirm'
import { FaceStatus } from './FaceStatus'
import { PunchPad } from './PunchPad'

const EMPLOYEE: Employee = {
  id: 1,
  first_name: 'Pia',
  last_name: 'Pin',
  employee_number: 'P1',
  has_pin: true,
  nfc_uid: null,
  today_status: 'ABSENCE',
}

describe('FaceConsent', () => {
  it('geht erst nach dem Häkchen weiter', () => {
    const onAccept = vi.fn()
    render(<FaceConsent employee={EMPLOYEE} onAccept={onAccept} onCancel={() => undefined} />)
    const next = screen.getByRole('button', { name: 'Weiter' })
    expect(next).toBeDisabled()
    fireEvent.click(next)
    expect(onAccept).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('checkbox'))
    expect(next).toBeEnabled()
    fireEvent.click(next)
    expect(onAccept).toHaveBeenCalledTimes(1)
  })

  it('nennt Freiwilligkeit, Speicherung, Widerruf und Rechtsgrundlage', () => {
    render(<FaceConsent employee={EMPLOYEE} onAccept={() => undefined} onCancel={() => undefined} />)
    const text = document.body.textContent ?? ''
    expect(text).toContain('freiwillig')
    expect(text).toContain('kein Foto')
    expect(text).toContain('jederzeit widerrufen')
    expect(text).toContain('Art. 9 Abs. 2 lit. a DSGVO')
  })

  it('zeigt einen Fehler und lässt sich abbrechen', () => {
    const onCancel = vi.fn()
    render(<FaceConsent employee={EMPLOYEE} error="Mist" onAccept={() => undefined} onCancel={onCancel} />)
    expect(screen.getByText('Mist')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Abbrechen' }))
    expect(onCancel).toHaveBeenCalled()
  })
})

describe('FaceStatus', () => {
  it('zeigt den Versuch während der Aufnahme', () => {
    render(<FaceStatus employee={EMPLOYEE} status="capturing" attempt={2} maxAttempts={3} onCancel={() => undefined} />)
    expect(screen.getByText('Bitte in die Kamera schauen')).toBeInTheDocument()
    expect(screen.getByText('Versuch 2 von 3')).toBeInTheDocument()
  })

  it('blendet den Versuch bei nur einem möglichen Versuch aus', () => {
    render(<FaceStatus employee={EMPLOYEE} status="capturing" attempt={1} maxAttempts={1} onCancel={() => undefined} />)
    expect(screen.queryByText(/Versuch/)).toBeNull()
  })

  it('hat beim Prüfen und Speichern keine Abbruch-Schaltfläche', () => {
    const { rerender } = render(<FaceStatus employee={EMPLOYEE} status="checking" onCancel={() => undefined} />)
    expect(screen.queryByRole('button')).toBeNull()
    rerender(<FaceStatus employee={EMPLOYEE} status="saving" onCancel={() => undefined} />)
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('bietet nach „nicht bestätigt“ nochmal oder PIN an', () => {
    const onRetry = vi.fn()
    const onUsePin = vi.fn()
    render(<FaceStatus employee={EMPLOYEE} status="failed" onRetry={onRetry} onUsePin={onUsePin} onCancel={() => undefined} />)
    fireEvent.click(screen.getByRole('button', { name: 'Nochmal versuchen' }))
    fireEvent.click(screen.getByRole('button', { name: 'Mit PIN bestätigen' }))
    expect(onRetry).toHaveBeenCalled()
    expect(onUsePin).toHaveBeenCalled()
  })

  it('zeigt Fehlertext und ohne PIN keine PIN-Schaltfläche', () => {
    render(<FaceStatus employee={EMPLOYEE} status="error" message="Kamera weg" onCancel={() => undefined} />)
    expect(screen.getByText('Kamera weg')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Mit PIN bestätigen' })).toBeNull()
  })

  it('bestätigt Einrichten und Widerruf mit „Weiter“', () => {
    const { rerender } = render(<FaceStatus employee={EMPLOYEE} status="done" onCancel={() => undefined} />)
    expect(screen.getByText(/Gesichtsprüfung eingerichtet/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Weiter' })).toBeInTheDocument()
    rerender(<FaceStatus employee={EMPLOYEE} status="removed" onCancel={() => undefined} />)
    expect(screen.getByText(/widerrufen, Daten gelöscht/)).toBeInTheDocument()
  })
})

describe('PunchPad: Gesichtsprüfung', () => {
  const base = {
    employee: EMPLOYEE,
    isSubmitting: false,
    error: null,
    balance: null,
    leaveEntitlement: null,
    onPunch: () => undefined,
    onCancel: () => undefined,
  }

  it('zeigt die Schaltfläche nur, wenn sie übergeben wird', () => {
    const { rerender } = render(<PunchPad {...base} />)
    expect(screen.queryByText(/Gesichtsprüfung/)).toBeNull()
    const onClick = vi.fn()
    rerender(<PunchPad {...base} faceAction={{ label: 'Gesichtsprüfung einrichten (freiwillig)', onClick }} />)
    fireEvent.click(screen.getByText('Gesichtsprüfung einrichten (freiwillig)'))
    expect(onClick).toHaveBeenCalledTimes(1)
  })

  it('sperrt die Schaltfläche beim Senden', () => {
    render(<PunchPad {...base} isSubmitting faceAction={{ label: 'Gesichtsprüfung widerrufen', onClick: () => undefined }} />)
    expect(screen.getByText('Gesichtsprüfung widerrufen')).toBeDisabled()
  })
})


describe('FaceRemoveConfirm', () => {
  it('fragt nach und löscht erst nach „Ja, widerrufen“', () => {
    const onConfirm = vi.fn()
    const onCancel = vi.fn()
    render(<FaceRemoveConfirm employee={EMPLOYEE} onConfirm={onConfirm} onCancel={onCancel} />)
    expect(screen.getByText('Gesichtsprüfung wirklich widerrufen?')).toBeInTheDocument()
    expect(document.body.textContent).toContain('endgültig gelöscht')
    expect(onConfirm).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Abbrechen' }))
    expect(onCancel).toHaveBeenCalledTimes(1)
    expect(onConfirm).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Ja, widerrufen' }))
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('sperrt beide Schaltflächen beim Senden', () => {
    render(<FaceRemoveConfirm employee={EMPLOYEE} isSubmitting onConfirm={() => undefined} onCancel={() => undefined} />)
    expect(screen.getByRole('button', { name: 'Ja, widerrufen' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Abbrechen' })).toBeDisabled()
  })
})
