/** Gesichtsprüfung beim Stempeln: Versuche, Ausgänge, Fehlerfälle. */
import { describe, expect, it, vi } from 'vitest'
import { ApiError, NetworkError } from './api'
import { FACE_CONSENT_VERSION, MAX_FACE_ATTEMPTS, runFaceCheck } from './faceCheck'
import type { FaceCaptureResult } from './nativeFace'

const VECTOR: FaceCaptureResult = { status: 'ok', embedding: [1, 0], modelId: 'sface-2021dec' }

function deps(captures: FaceCaptureResult[], verify: () => Promise<{ match: boolean }>) {
  const queue = [...captures]
  const capture = vi.fn(async () => queue.shift() ?? ({ status: 'cancelled' } as FaceCaptureResult))
  const onAttempt = vi.fn()
  return { capture, verify: vi.fn(verify), onAttempt }
}

describe('runFaceCheck', () => {
  it('hat höchstens drei Versuche und die Einwilligung die Fassung 1', () => {
    expect(MAX_FACE_ATTEMPTS).toBe(3)
    expect(FACE_CONSENT_VERSION).toBe(1)
  })

  it('gibt den Nachweis des Servers beim Treffer weiter', async () => {
    const d = deps([VECTOR], async () => ({ match: true, proof: 'nachweis-1' }))
    expect(await runFaceCheck(d)).toEqual({ kind: 'match', proof: 'nachweis-1' })
  })

  it('bestätigt beim ersten Treffer', async () => {
    const d = deps([VECTOR], async () => ({ match: true }))
    expect(await runFaceCheck(d)).toEqual({ kind: 'match' })
    expect(d.capture).toHaveBeenCalledTimes(1)
    expect(d.verify).toHaveBeenCalledWith({ embedding: [1, 0], model_id: 'sface-2021dec' })
    expect(d.onAttempt).toHaveBeenCalledWith(1)
  })

  it('versucht es nach „passt nicht“ erneut und gibt nach drei Versuchen auf', async () => {
    const d = deps([VECTOR, VECTOR, VECTOR, VECTOR], async () => ({ match: false }))
    expect(await runFaceCheck(d)).toEqual({ kind: 'failed' })
    expect(d.capture).toHaveBeenCalledTimes(3)
    expect(d.onAttempt.mock.calls.map((c) => c[0])).toEqual([1, 2, 3])
  })

  it('zählt „kein Gesicht“ und „Lebenderkennung nicht bestanden“ als Versuch ohne Server-Aufruf', async () => {
    const d = deps([{ status: 'no_face' }, { status: 'liveness_failed' }, VECTOR], async () => ({ match: true }))
    expect(await runFaceCheck(d)).toEqual({ kind: 'match' })
    expect(d.verify).toHaveBeenCalledTimes(1)
    const none = deps([{ status: 'no_face' }, { status: 'no_face' }, { status: 'no_face' }], async () => ({ match: true }))
    expect(await runFaceCheck(none)).toEqual({ kind: 'failed' })
    expect(none.verify).not.toHaveBeenCalled()
  })

  it('bricht ab, wenn die Person abbricht', async () => {
    const d = deps([{ status: 'cancelled' }], async () => ({ match: true }))
    expect(await runFaceCheck(d)).toEqual({ kind: 'cancelled' })
    expect(d.verify).not.toHaveBeenCalled()
  })

  it('gibt Fehler der Kamera weiter', async () => {
    const d = deps([{ status: 'error', message: 'Kamera weg' }], async () => ({ match: true }))
    expect(await runFaceCheck(d)).toEqual({ kind: 'error', message: 'Kamera weg' })
  })

  it('prüft offline nicht (Stempeln läuft wie bisher weiter)', async () => {
    const d = deps([VECTOR], async () => {
      throw new NetworkError()
    })
    expect(await runFaceCheck(d)).toEqual({ kind: 'skipped' })
  })

  it('verlangt eine neue Einrichtung bei Modellwechsel, unbrauchbarer oder fehlender Vorlage', async () => {
    for (const code of ['FACE_MODEL_MISMATCH', 'FACE_TEMPLATE_UNUSABLE', 'FACE_NOT_REGISTERED']) {
      const d = deps([VECTOR], async () => {
        throw new ApiError(409, code, 'x')
      })
      expect(await runFaceCheck(d), code).toEqual({ kind: 'reregister' })
    }
  })

  it('behandelt eine Sperre wie „nicht bestanden“ (nur noch PIN)', async () => {
    const d = deps([VECTOR], async () => {
      throw new ApiError(429, 'FACE_LOCKED', 'gesperrt')
    })
    expect(await runFaceCheck(d)).toEqual({ kind: 'failed' })
    expect(d.capture).toHaveBeenCalledTimes(1)
  })

  it('meldet andere Serverfehler mit ihrer Nachricht', async () => {
    const api = deps([VECTOR], async () => {
      throw new ApiError(403, 'FACE_DISABLED', 'Die Gesichtsprüfung ist nicht eingeschaltet.')
    })
    expect(await runFaceCheck(api)).toEqual({ kind: 'error', message: 'Die Gesichtsprüfung ist nicht eingeschaltet.' })
    const unknown = deps([VECTOR], async () => {
      throw new Error('boom')
    })
    expect(await runFaceCheck(unknown)).toEqual({ kind: 'error', message: 'Gesichtsprüfung fehlgeschlagen.' })
  })
})
