import type { Employee } from '../api'

export type FaceStatusKind = 'capturing' | 'checking' | 'saving' | 'done' | 'removed' | 'error' | 'failed'

/** Zwischenbild der Gesichtsprüfung (Aufnahme läuft, Prüfung, Ergebnis). Die Kamera selbst zeigt die App. */
export function FaceStatus({
  employee,
  status,
  message,
  attempt,
  maxAttempts,
  onRetry,
  onUsePin,
  onCancel,
}: {
  employee: Employee
  status: FaceStatusKind
  message?: string
  attempt?: number
  maxAttempts?: number
  /** Nach nicht bestandener Prüfung nochmal versuchen */
  onRetry?: () => void
  /** Mit PIN statt Gesicht bestätigen */
  onUsePin?: () => void
  onCancel: () => void
}) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-6 bg-slate-950 p-6 text-center text-white">
      <h1 className="text-3xl font-semibold">
        {employee.first_name} {employee.last_name}
      </h1>
      {status === 'capturing' && (
        <>
          <div className="flex h-40 w-40 animate-pulse items-center justify-center rounded-full border-4 border-emerald-500 text-6xl">☺</div>
          <p className="text-2xl">Bitte in die Kamera schauen</p>
          {attempt && maxAttempts && maxAttempts > 1 && (
            <p className="text-slate-400">
              Versuch {attempt} von {maxAttempts}
            </p>
          )}
        </>
      )}
      {status === 'checking' && <p className="text-2xl text-slate-300">Prüfe…</p>}
      {status === 'saving' && <p className="text-2xl text-slate-300">Speichere…</p>}
      {status === 'done' && <p className="text-2xl text-emerald-400">{message ?? '✓ Gesichtsprüfung eingerichtet.'}</p>}
      {status === 'removed' && <p className="text-2xl text-emerald-400">{message ?? '✓ Gesichtsprüfung widerrufen, Daten gelöscht.'}</p>}
      {status === 'failed' && <p className="text-2xl text-amber-400">{message ?? 'Gesicht nicht erkannt.'}</p>}
      {status === 'error' && <p className="text-xl text-red-400">{message}</p>}
      <div className="flex flex-wrap justify-center gap-4">
        {status === 'failed' && onRetry && (
          <button type="button" onClick={onRetry} className="rounded-lg bg-emerald-600 px-6 py-3 text-lg font-semibold text-white">
            Nochmal versuchen
          </button>
        )}
        {(status === 'failed' || status === 'error') && onUsePin && (
          <button type="button" onClick={onUsePin} className="rounded-lg bg-slate-700 px-6 py-3 text-lg text-white">
            Mit PIN bestätigen
          </button>
        )}
        {status !== 'checking' && status !== 'saving' && (
          <button type="button" onClick={onCancel} className="rounded-lg border border-slate-700 px-6 py-3 text-lg text-slate-300">
            {status === 'done' || status === 'removed' ? 'Weiter' : 'Abbrechen'}
          </button>
        )}
      </div>
    </div>
  )
}
