/** Gesichtsaufnahme über die Android-App: Verfügbarkeit, Prüfung der Antwort, Zeitlimit. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { CAPTURE_TIMEOUT_MS, captureFace, livenessForApp, nativeFaceAvailable, nativeFaceModelId, parseFaceResult } from './nativeFace'
import type { HR3000Native } from './nativeBridge'

const NATIVE_ID = 'and1-Qk3x9vB2mN8pL4tR7wY1zA5cE6fH0jK2sD9gU3iO7qV'

function unitVector(size = 128): number[] {
  const v = new Array<number>(size).fill(0)
  v[0] = 1
  return v
}

function installBridge(overrides: Partial<HR3000Native> = {}): HR3000Native {
  const bridge: HR3000Native = {
    installationId: () => NATIVE_ID,
    setKeepAwake: vi.fn(),
    appVersion: () => '1.4.0',
    platform: () => 'android',
    faceModelId: () => 'sface-2021dec',
    startFaceCapture: vi.fn(),
    startFaceCaptureWithLiveness: vi.fn(),
    cancelFaceCapture: vi.fn(),
    ...overrides,
  }
  window.HR3000Native = bridge
  return bridge
}

/** Aufruf der zuletzt gestarteten Aufnahme (neue oder alte Brücken-Methode) */
function lastStart(bridge: HR3000Native): string[] {
  const withLiveness = (bridge.startFaceCaptureWithLiveness as ReturnType<typeof vi.fn> | undefined)?.mock.calls.at(-1)
  const plain = (bridge.startFaceCapture as ReturnType<typeof vi.fn>).mock.calls.at(-1)
  return (withLiveness ?? plain) as string[]
}

/** Antwort der App für die zuletzt gestartete Aufnahme */
function reply(bridge: HR3000Native, body: Record<string, unknown>) {
  const [requestId] = lastStart(bridge)
  window.__hr3000FaceResult?.(JSON.stringify({ requestId, ...body }))
}

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
  delete window.HR3000Native
  window.__hr3000FaceResult = undefined
})

describe('Verfügbarkeit', () => {
  it('fehlt im Browser und ohne Gesichts-Funktionen der App', () => {
    expect(nativeFaceModelId()).toBeNull()
    expect(nativeFaceAvailable()).toBe(false)
    installBridge({ faceModelId: undefined })
    expect(nativeFaceAvailable()).toBe(false)
    installBridge({ startFaceCapture: undefined })
    expect(nativeFaceAvailable()).toBe(false)
  })

  it('braucht eine Modellkennung (leer = kein Modell in der App)', () => {
    installBridge({ faceModelId: () => '' })
    expect(nativeFaceAvailable()).toBe(false)
    installBridge()
    expect(nativeFaceModelId()).toBe('sface-2021dec')
    expect(nativeFaceAvailable()).toBe(true)
  })

  it('verwirft seltsame Kennungen und Ausnahmen der App', () => {
    for (const bad of ['ab', 'Mit Leerzeichen', 'GROSS', 'x'.repeat(51), '<script>']) {
      installBridge({ faceModelId: () => bad })
      expect(nativeFaceModelId(), bad).toBeNull()
    }
    installBridge({
      faceModelId: () => {
        throw new Error('kaputt')
      },
    })
    expect(nativeFaceModelId()).toBeNull()
  })
})

describe('parseFaceResult', () => {
  const id = 'r1'
  const ok = (extra: Record<string, unknown> = {}) =>
    JSON.stringify({ requestId: id, status: 'ok', embedding: unitVector(), modelId: 'sface-2021dec', ...extra })

  it('nimmt einen passenden Vektor an', () => {
    const parsed = parseFaceResult(ok(), id)
    expect(parsed).toEqual({ status: 'ok', embedding: unitVector(), modelId: 'sface-2021dec' })
  })

  it('gibt einfache Statuswerte weiter', () => {
    for (const status of ['cancelled', 'no_face', 'liveness_failed'] as const) {
      expect(parseFaceResult(JSON.stringify({ requestId: id, status }), id)).toEqual({ status })
    }
  })

  it('ignoriert fremde Anfragen, kaputtes JSON und Nicht-Objekte', () => {
    expect(parseFaceResult(ok(), 'andere')).toBeNull()
    expect(parseFaceResult('{kaputt', id)).toBeNull()
    expect(parseFaceResult('42', id)).toBeNull()
    expect(parseFaceResult('null', id)).toBeNull()
  })

  it('lehnt unbrauchbare Vektoren ab', () => {
    const bad: Array<Record<string, unknown>> = [
      { embedding: unitVector(10) },
      { embedding: unitVector(513) },
      { embedding: new Array(128).fill(0) },
      { embedding: [...unitVector().slice(1), 5] },
      { embedding: [...unitVector().slice(1), '1'] },
      { embedding: [...unitVector().slice(1), null] },
      { embedding: 'nope' },
      { modelId: 'Falsch!' },
      { modelId: 5 },
    ]
    for (const extra of bad) {
      expect(parseFaceResult(ok(extra), id), JSON.stringify(extra).slice(0, 40)).toMatchObject({ status: 'error' })
    }
  })

  it('macht aus unbekannten Status eine Fehlermeldung (gekürzt)', () => {
    expect(parseFaceResult(JSON.stringify({ requestId: id, status: 'error', message: 'Kamera weg' }), id)).toEqual({
      status: 'error',
      message: 'Kamera weg',
    })
    const long = parseFaceResult(JSON.stringify({ requestId: id, status: 'boom', message: 'x'.repeat(500) }), id)
    expect(long).toMatchObject({ status: 'error' })
    expect((long as { message: string }).message.length).toBe(200)
    expect(parseFaceResult(JSON.stringify({ requestId: id, status: 'boom' }), id)).toEqual({ status: 'error', message: 'Kamera-Fehler.' })
  })
})

describe('captureFace', () => {
  it('meldet „nicht verfügbar“, wenn die App es nicht kann', async () => {
    expect(await captureFace('verify')).toEqual({ status: 'error', message: 'Gesichtsprüfung nicht verfügbar.' })
  })

  it('startet die Aufnahme mit Zweck und liefert den Vektor', async () => {
    const bridge = installBridge()
    const promise = captureFace('register')
    expect(bridge.startFaceCaptureWithLiveness).toHaveBeenCalledWith(expect.stringMatching(/^face-/), 'register', 'blink')
    reply(bridge, { status: 'ok', embedding: unitVector(), modelId: 'sface-2021dec' })
    expect(await promise).toMatchObject({ status: 'ok', modelId: 'sface-2021dec' })
    expect(window.__hr3000FaceResult).toBeUndefined() // Rückruf wieder aufgeräumt
  })

  it('ignoriert Antworten zu anderen Anfragen', async () => {
    const bridge = installBridge()
    const promise = captureFace('verify')
    window.__hr3000FaceResult?.(JSON.stringify({ requestId: 'alt', status: 'cancelled' }))
    reply(bridge, { status: 'no_face' })
    expect(await promise).toEqual({ status: 'no_face' })
  })

  it('nimmt nur die erste Antwort', async () => {
    const bridge = installBridge()
    const promise = captureFace('verify')
    const handler = window.__hr3000FaceResult
    reply(bridge, { status: 'cancelled' })
    handler?.(JSON.stringify({ requestId: 'egal', status: 'no_face' }))
    expect(await promise).toEqual({ status: 'cancelled' })
  })

  it('bricht nach dem Zeitlimit ab und sagt es der App', async () => {
    const bridge = installBridge()
    const promise = captureFace('verify', { timeoutMs: 5000 })
    await vi.advanceTimersByTimeAsync(5000)
    expect(await promise).toEqual({ status: 'cancelled' })
    expect(bridge.cancelFaceCapture).toHaveBeenCalledTimes(1)
    expect(CAPTURE_TIMEOUT_MS).toBe(60_000)
  })

  it('übersteht eine App ohne Abbruch-Funktion', async () => {
    installBridge({ cancelFaceCapture: undefined })
    const promise = captureFace('verify', { timeoutMs: 1000 })
    await vi.advanceTimersByTimeAsync(1000)
    expect(await promise).toEqual({ status: 'cancelled' })
  })

  it('meldet einen Fehler, wenn die App beim Start eine Ausnahme wirft', async () => {
    const boom = () => {
      throw new Error('weg')
    }
    installBridge({ startFaceCapture: boom, startFaceCaptureWithLiveness: boom })
    expect(await captureFace('verify')).toEqual({ status: 'error', message: 'Kamera konnte nicht gestartet werden.' })
    expect(window.__hr3000FaceResult).toBeUndefined()
  })
})


describe('Lebenderkennung', () => {
  it('übersetzt die Einstellung der Firma in die Schreibweise der App (unbekannt = blinzeln)', () => {
    expect(livenessForApp('BLINK')).toBe('blink')
    expect(livenessForApp('BLINK_OR_TURN')).toBe('blink_or_turn')
    expect(livenessForApp('OFF')).toBe('off')
    for (const bad of [undefined, null, '', 'off', 'TURN', 'x']) expect(livenessForApp(bad as string | null | undefined), String(bad)).toBe('blink')
  })

  it('gibt die Einstellung an die App weiter', async () => {
    const bridge = installBridge()
    const promise = captureFace('verify', { liveness: 'off' })
    expect(bridge.startFaceCaptureWithLiveness).toHaveBeenCalledWith(expect.any(String), 'verify', 'off')
    reply(bridge, { status: 'cancelled' })
    await promise
  })

  it('nimmt bei einer älteren App ohne die neue Methode die einfache und fragt immer nach Blinzeln', async () => {
    const bridge = installBridge({ startFaceCaptureWithLiveness: undefined })
    const promise = captureFace('verify', { liveness: 'off' })
    expect(bridge.startFaceCapture).toHaveBeenCalledWith(expect.any(String), 'verify')
    reply(bridge, { status: 'cancelled' })
    await promise
  })
})
