import { ApiError, NetworkError } from './api'
import type { FaceCaptureResult } from './nativeFace'

/** Höchstzahl der Versuche je Stempelung, danach geht es nur noch mit PIN weiter. */
export const MAX_FACE_ATTEMPTS = 3

/** Fassung des Einwilligungstextes (muss zu CONSENT_VERSION im Backend passen, app/schemas/face.py). */
export const FACE_CONSENT_VERSION = 1

export type FaceOutcome =
  /** Gesicht passt; `proof` ersetzt beim Stempeln den PIN (kurz gültig) */
  | { kind: 'match'; proof?: string }
  /** Gesicht passt nach allen Versuchen nicht (oder zu oft nicht erkannt) → nur noch PIN */
  | { kind: 'failed' }
  /** Person hat abgebrochen */
  | { kind: 'cancelled' }
  /** Prüfung nicht möglich (offline): normales Stempeln ohne Gesichtsprüfung, wie offline üblich */
  | { kind: 'skipped' }
  /** Vorlage unbrauchbar/Modell gewechselt: neu einrichten, bis dahin nur PIN */
  | { kind: 'reregister' }
  | { kind: 'error'; message: string }

export interface FaceCheckDeps {
  capture: () => Promise<FaceCaptureResult>
  verify: (vector: { embedding: number[]; model_id: string }) => Promise<{ match: boolean; proof?: string | null }>
  /** Rückmeldung vor jedem Versuch (1-basiert), z. B. für die Anzeige „Versuch 2 von 3“ */
  onAttempt?: (attempt: number) => void
}

/** Eine Gesichtsprüfung mit bis zu MAX_FACE_ATTEMPTS Versuchen. Ohne Netz wird nicht geprüft (skipped). */
export async function runFaceCheck(deps: FaceCheckDeps): Promise<FaceOutcome> {
  for (let attempt = 1; attempt <= MAX_FACE_ATTEMPTS; attempt += 1) {
    deps.onAttempt?.(attempt)
    const captured = await deps.capture()
    if (captured.status === 'cancelled') return { kind: 'cancelled' }
    if (captured.status === 'error') return { kind: 'error', message: captured.message }
    if (captured.status !== 'ok') continue // kein Gesicht / Lebenderkennung nicht bestanden: nächster Versuch
    try {
      const { match, proof } = await deps.verify({ embedding: captured.embedding, model_id: captured.modelId })
      if (match) return { kind: 'match', ...(proof ? { proof } : {}) }
    } catch (err) {
      if (err instanceof NetworkError) return { kind: 'skipped' }
      if (err instanceof ApiError) {
        if (err.code === 'FACE_MODEL_MISMATCH' || err.code === 'FACE_TEMPLATE_UNUSABLE' || err.code === 'FACE_NOT_REGISTERED') {
          return { kind: 'reregister' }
        }
        if (err.code === 'FACE_LOCKED') return { kind: 'failed' }
        return { kind: 'error', message: err.message }
      }
      return { kind: 'error', message: 'Gesichtsprüfung fehlgeschlagen.' }
    }
  }
  return { kind: 'failed' }
}
