import { useEffect, useState } from 'react'
import type { Settings } from '../../api/queries/settings'
import { useUpdateSettingsMutation } from '../../api/queries/settings'
import { Input } from '../ui/input'
import { Label } from '../ui/label'
import { SettingsCard } from './DefaultsSettingsCard'

const MIN_PERCENT = 30
const MAX_PERCENT = 90

type Liveness = Settings['kiosk_face_liveness']

/** Lebenderkennung: schützt vor Fotos. Ohne sie genügt ein Bild der Person vor der Kamera. */
const LIVENESS_OPTIONS: { value: Liveness; title: string; description: string }[] = [
  { value: 'BLINK', title: 'Einmal blinzeln (Standard)', description: 'Schnell, hält Fotos ab. Ein kurzes Video würde sie überlisten.' },
  {
    value: 'BLINK_OR_TURN',
    title: 'Blinzeln oder Kopf drehen (zufällig)',
    description: 'Etwas aufwendiger, die Aufgabe wechselt zufällig; ein vorbereitetes Video passt seltener.',
  },
  {
    value: 'OFF',
    title: 'Keine Lebenderkennung',
    description: 'Am schnellsten, aber ein Foto der Person genügt. Nur wählen, wenn das Risiko bewusst getragen wird. Beim Einrichten wird weiter geblinzelt.',
  },
]

/** Gesichtsprüfung am Tablet: standardmäßig aus, freiwillig je Mitarbeiter, biometrisch (Art. 9 DSGVO). */
export function KioskFaceCard({ settings }: { settings: Settings }) {
  const update = useUpdateSettingsMutation()
  const [percent, setPercent] = useState(String(settings.kiosk_face_threshold_percent))
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => setPercent(String(settings.kiosk_face_threshold_percent)), [settings.kiosk_face_threshold_percent])

  async function save(payload: { kiosk_face_enabled?: boolean; kiosk_face_threshold_percent?: number; kiosk_face_liveness?: Liveness }) {
    setError(null)
    setMessage(null)
    try {
      await update.mutateAsync(payload)
      setMessage('Gespeichert.')
    } catch {
      setError('Bitte Eingaben prüfen.')
    }
  }

  function savePercent() {
    const value = Number(percent)
    if (!Number.isInteger(value) || value < MIN_PERCENT || value > MAX_PERCENT) {
      setMessage(null)
      setError(`Bitte eine ganze Zahl von ${MIN_PERCENT} bis ${MAX_PERCENT} eintragen.`)
      return
    }
    if (value !== settings.kiosk_face_threshold_percent) void save({ kiosk_face_threshold_percent: value })
  }

  return (
    <SettingsCard
      title="Gesichtsprüfung am Tablet (freiwillig)"
      description="Zusätzliche Bestätigung beim Stempeln, nur für Mitarbeiter, die sie selbst eingerichtet haben. Nur mit der Android-App „BusyLess HR Kiosk“ ab Version 1.4.0."
      message={message}
      error={error}
    >
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={settings.kiosk_face_enabled}
          disabled={update.isPending}
          onChange={(e) => void save({ kiosk_face_enabled: e.target.checked })}
        />
        <span>
          <span className="block font-medium text-slate-800">Gesichtsprüfung erlauben</span>
          <span className="block text-slate-500">
            Mitarbeiter mit PIN richten sie am Tablet selbst ein (Einwilligung, Bestätigung mit dem PIN) und können sie dort,
            im eigenen Bereich oder bei HR jederzeit widerrufen. Wer nicht teilnimmt, stempelt wie bisher; niemand wird zur
            Teilnahme verpflichtet. Nicht erkannt: nach drei Versuchen geht es mit dem PIN weiter (im Audit-Protokoll). Ohne Netz wird
            nicht geprüft.
          </span>
        </span>
      </label>
      <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
        <p className="font-medium">Datenschutz</p>
        <p>
          Gesichtsmerkmale sind biometrische Daten (Art. 9 DSGVO). Gespeichert wird nur ein verschlüsselter Merkmalswert, kein
          Foto; das Kamerabild bleibt auf dem Tablet. Rechtsgrundlage ist die freiwillige Einwilligung. Vor dem Einschalten
          bitte die Datenschutz-Folgenabschätzung, die Information der Mitarbeiter und gegebenenfalls die Mitbestimmung des
          Betriebsrats klären.
        </p>
      </div>
      {settings.kiosk_face_enabled && (
        <div role="radiogroup" aria-label="Lebenderkennung" className="flex flex-col gap-2">
          <p className="text-sm font-medium text-slate-800">Lebenderkennung</p>
          {LIVENESS_OPTIONS.map((option) => (
            <label key={option.value} className="flex items-start gap-2 text-sm">
              <input
                type="radio"
                name="face_liveness"
                className="mt-1"
                checked={settings.kiosk_face_liveness === option.value}
                disabled={update.isPending}
                onChange={() => void save({ kiosk_face_liveness: option.value })}
              />
              <span>
                <span className="block font-medium text-slate-800">{option.title}</span>
                <span className="block text-slate-500">{option.description}</span>
              </span>
            </label>
          ))}
          {settings.kiosk_face_liveness === 'OFF' && (
            <p className="rounded-md border border-red-200 bg-red-50 p-2 text-sm text-red-800">
              Ohne Lebenderkennung kann jemand mit einem Foto für einen Kollegen stempeln, sobald die Gesichtsprüfung den PIN ersetzt.
            </p>
          )}
        </div>
      )}
      {settings.kiosk_face_enabled && (
        <div className="flex max-w-xs flex-col gap-1.5">
          <Label htmlFor="face_threshold">Schwelle für „passt“ (Prozent)</Label>
          <Input
            id="face_threshold"
            inputMode="numeric"
            value={percent}
            disabled={update.isPending}
            onChange={(e) => setPercent(e.target.value)}
            onBlur={savePercent}
          />
          <p className="text-xs text-slate-500">
            Standard 55. Höher = strenger (mehr Fehlablehnungen), niedriger = großzügiger. Erlaubt: {MIN_PERCENT}–{MAX_PERCENT}.
          </p>
        </div>
      )}
    </SettingsCard>
  )
}
