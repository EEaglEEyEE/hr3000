import { nativeBridge } from './nativeBridge'

/** Gesichtsaufnahme über die Android-App (kiosk-android, FaceCaptureActivity). Das Bild bleibt in der App;
 * zur Seite kommt nur der Merkmalsvektor. Im Browser gibt es das nicht – dann bleibt es beim bisherigen
 * Stempeln (Chip/PIN). */

export type FacePurpose = 'register' | 'verify'

/** Lebenderkennung wie in den Einstellungen der Firma (`face_liveness`), in der Schreibweise der App. */
export type FaceLiveness = 'blink' | 'blink_or_turn' | 'off'

export function livenessForApp(setting: string | null | undefined): FaceLiveness {
  if (setting === 'BLINK_OR_TURN') return 'blink_or_turn'
  if (setting === 'OFF') return 'off'
  return 'blink' // Standard und alles Unbekannte: der sichere Fall
}

export type FaceCaptureResult =
  | { status: 'ok'; embedding: number[]; modelId: string }
  | { status: 'cancelled' }
  | { status: 'no_face' }
  | { status: 'liveness_failed' }
  | { status: 'error'; message: string }

const MODEL_ID = /^[a-z0-9][a-z0-9._-]{2,49}$/
const MIN_DIMENSIONS = 64
const MAX_DIMENSIONS = 512
/** Obergrenze für eine Aufnahme; danach gilt sie als abgebrochen (die App hat ein eigenes, kürzeres Limit). */
export const CAPTURE_TIMEOUT_MS = 60_000

/** Kennung des Gesichtsmodells der App; null, wenn es keine App, keine Funktion oder kein Modell gibt. */
export function nativeFaceModelId(): string | null {
  const bridge = nativeBridge()
  if (!bridge || typeof bridge.faceModelId !== 'function' || typeof bridge.startFaceCapture !== 'function') return null
  try {
    const id = String(bridge.faceModelId() ?? '').trim()
    return MODEL_ID.test(id) ? id : null
  } catch {
    return null
  }
}

export function nativeFaceAvailable(): boolean {
  return nativeFaceModelId() !== null
}

/** Prüft die Antwort der App: nur plausible, endliche Vektoren der erwarteten Länge, auf Länge 1 normiert. */
export function parseFaceResult(json: string, requestId: string): FaceCaptureResult | null {
  let raw: unknown
  try {
    raw = JSON.parse(json)
  } catch {
    return null
  }
  if (typeof raw !== 'object' || raw === null) return null
  const data = raw as Record<string, unknown>
  if (data.requestId !== requestId) return null
  switch (data.status) {
    case 'cancelled':
    case 'no_face':
    case 'liveness_failed':
      return { status: data.status }
    case 'ok': {
      const embedding = data.embedding
      const modelId = data.modelId
      if (
        !Array.isArray(embedding) ||
        embedding.length < MIN_DIMENSIONS ||
        embedding.length > MAX_DIMENSIONS ||
        embedding.some((x) => typeof x !== 'number' || !Number.isFinite(x) || Math.abs(x) > 10) ||
        typeof modelId !== 'string' ||
        !MODEL_ID.test(modelId)
      ) {
        return { status: 'error', message: 'Ungültige Antwort der Kamera.' }
      }
      const norm = Math.sqrt((embedding as number[]).reduce((sum, x) => sum + x * x, 0))
      if (norm < 0.9 || norm > 1.1) return { status: 'error', message: 'Ungültige Antwort der Kamera.' }
      return { status: 'ok', embedding: embedding as number[], modelId }
    }
    default:
      return { status: 'error', message: typeof data.message === 'string' ? data.message.slice(0, 200) : 'Kamera-Fehler.' }
  }
}

let counter = 0

/** Öffnet die Kamera-Ansicht der App und wartet auf das Ergebnis. Eine Aufnahme zur Zeit; ein neuer Aufruf
 * bricht den vorigen ab. */
export function captureFace(
  purpose: FacePurpose,
  options: { timeoutMs?: number; liveness?: FaceLiveness } = {},
): Promise<FaceCaptureResult> {
  const timeoutMs = options.timeoutMs ?? CAPTURE_TIMEOUT_MS
  const liveness = options.liveness ?? 'blink'
  const bridge = nativeBridge()
  if (!bridge || typeof bridge.startFaceCapture !== 'function' || !nativeFaceAvailable()) {
    return Promise.resolve({ status: 'error', message: 'Gesichtsprüfung nicht verfügbar.' })
  }
  // Ältere App-Fassung ohne die Lebenderkennungs-Einstellung: immer blinzeln (sicherer Standard)
  const start = (requestId: string, p: string) =>
    typeof bridge.startFaceCaptureWithLiveness === 'function'
      ? bridge.startFaceCaptureWithLiveness(requestId, p, liveness)
      : bridge.startFaceCapture!(requestId, p)
  counter += 1
  const requestId = `face-${Date.now().toString(36)}-${counter}`
  return new Promise<FaceCaptureResult>((resolve) => {
    let finished = false
    const finish = (result: FaceCaptureResult) => {
      if (finished) return
      finished = true
      clearTimeout(timer)
      if (window.__hr3000FaceResult === handler) window.__hr3000FaceResult = undefined
      resolve(result)
    }
    const handler = (json: string) => {
      const parsed = parseFaceResult(json, requestId)
      if (parsed) finish(parsed)
    }
    const timer = setTimeout(() => {
      try {
        bridge.cancelFaceCapture?.()
      } catch {
        // App ohne Abbruch-Funktion: Ergebnis wird ohnehin verworfen
      }
      finish({ status: 'cancelled' })
    }, timeoutMs)
    window.__hr3000FaceResult = handler
    try {
      start(requestId, purpose)
    } catch {
      finish({ status: 'error', message: 'Kamera konnte nicht gestartet werden.' })
    }
  })
}
