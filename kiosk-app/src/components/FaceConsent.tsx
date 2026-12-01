import { useState } from 'react'
import type { Employee } from '../api'

/** Einwilligung zur freiwilligen Gesichtsprüfung (biometrisch, Art. 9 DSGVO). Ohne Häkchen kein Weiter.
 * Bei inhaltlicher Änderung FACE_CONSENT_VERSION (faceCheck.ts) und CONSENT_VERSION im Backend hochzählen. */
export function FaceConsent({
  employee,
  error,
  onAccept,
  onCancel,
}: {
  employee: Employee
  error?: string | null
  onAccept: () => void
  onCancel: () => void
}) {
  const [agreed, setAgreed] = useState(false)
  return (
    <div className="flex h-full flex-col items-center justify-center gap-5 bg-slate-950 p-6 text-white">
      <h1 className="text-3xl font-semibold">
        {employee.first_name} {employee.last_name}
      </h1>
      <h2 className="text-2xl">Gesichtsprüfung einrichten (freiwillig)</h2>
      <ul className="max-w-2xl list-disc space-y-2 pl-6 text-lg text-slate-200">
        <li>Beim Stempeln wird zusätzlich Ihr Gesicht bestätigt. Das ist freiwillig: Ohne Gesichtsprüfung stempeln Sie wie bisher mit Chip oder PIN, ohne Nachteile.</li>
        <li>Gespeichert wird nur ein verschlüsselter Merkmalswert, kein Foto. Das Kamerabild bleibt auf diesem Tablet und wird weder übertragen noch gespeichert.</li>
        <li>Sie können die Einwilligung jederzeit widerrufen: am Tablet, im eigenen Bereich oder bei HR. Dann wird der Merkmalswert gelöscht.</li>
        <li>Rechtsgrundlage ist Ihre Einwilligung (Art. 9 Abs. 2 lit. a DSGVO).</li>
      </ul>
      <label className="flex max-w-2xl items-start gap-3 text-lg">
        <input
          type="checkbox"
          checked={agreed}
          onChange={(e) => setAgreed(e.target.checked)}
          className="mt-1 h-6 w-6 accent-emerald-500"
        />
        <span>Ich willige freiwillig in die Gesichtsprüfung beim Stempeln ein.</span>
      </label>
      {error && <p className="text-red-400">{error}</p>}
      <div className="flex gap-4">
        <button type="button" onClick={onCancel} className="rounded-lg border border-slate-700 px-6 py-3 text-lg text-slate-300">
          Abbrechen
        </button>
        <button
          type="button"
          disabled={!agreed}
          onClick={onAccept}
          className="rounded-lg bg-emerald-600 px-8 py-3 text-lg font-semibold text-white disabled:opacity-40"
        >
          Weiter
        </button>
      </div>
    </div>
  )
}
