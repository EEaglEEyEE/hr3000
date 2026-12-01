import { useState } from 'react'
import { useDeleteEmployeeFaceMutation, useDeleteOwnFaceMutation, useEmployeeFaceQuery, useOwnFaceQuery } from '../../api/queries/face'
import { Button } from '../ui/button'

function formatDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(iso.endsWith('Z') ? iso : `${iso}Z`)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('de-DE')
}

function Info({
  registered,
  registeredAt,
  onDelete,
  pending,
  error,
  deleteLabel,
  intro,
}: {
  registered: boolean
  registeredAt?: string | null
  onDelete: () => void
  pending: boolean
  error: string | null
  deleteLabel: string
  intro: string
}) {
  const [confirming, setConfirming] = useState(false)
  if (!registered) {
    return <p className="text-sm text-slate-500">Keine Gesichtsprüfung eingerichtet. {intro}</p>
  }
  const since = formatDate(registeredAt)
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-slate-700">
        Gesichtsprüfung eingerichtet{since ? ` seit ${since}` : ''}. Gespeichert ist nur ein verschlüsselter Merkmalswert, kein Foto.
      </p>
      {!confirming ? (
        <Button type="button" size="sm" variant="outline" className="self-start" onClick={() => setConfirming(true)}>
          {deleteLabel}
        </Button>
      ) : (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-slate-700">Merkmalswert unwiderruflich löschen? Danach stempelt die Person wieder ohne Gesichtsprüfung.</span>
          <Button type="button" size="sm" variant="destructive" disabled={pending} onClick={onDelete}>
            Ja, löschen
          </Button>
          <Button type="button" size="sm" variant="outline" disabled={pending} onClick={() => setConfirming(false)}>
            Abbrechen
          </Button>
        </div>
      )}
      {error && <p className="text-sm text-red-600">{error}</p>}
    </div>
  )
}

/** Mitarbeiterformular (HR): Stand der freiwilligen Gesichtsprüfung, Vorlage löschen (z. B. auf Wunsch). */
export function EmployeeFaceInfo({ employeeId }: { employeeId: number }) {
  const query = useEmployeeFaceQuery(employeeId)
  const remove = useDeleteEmployeeFaceMutation(employeeId)
  if (query.isLoading) return <p className="text-sm text-slate-500">Lädt…</p>
  if (query.isError) return null
  return (
    <Info
      registered={Boolean(query.data?.registered)}
      registeredAt={query.data?.registered_at}
      onDelete={() => remove.mutate()}
      pending={remove.isPending}
      error={remove.isError ? 'Löschen fehlgeschlagen.' : null}
      deleteLabel="Gesichtsprüfung löschen"
      intro="Mitarbeiter richten sie freiwillig am Tablet ein (wenn der Schalter unter Einstellungen → Kiosk an ist)."
    />
  )
}

/** „Mein Bereich“ → „Meine Daten“: eigene Gesichtsprüfung ansehen und widerrufen. */
export function OwnFaceInfo() {
  const query = useOwnFaceQuery()
  const remove = useDeleteOwnFaceMutation()
  if (query.isLoading || query.isError || !query.data?.registered) return null
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-base font-semibold text-slate-900">Gesichtsprüfung am Tablet</h3>
      <Info
        registered
        registeredAt={query.data.registered_at}
        onDelete={() => remove.mutate()}
        pending={remove.isPending}
        error={remove.isError ? 'Widerruf fehlgeschlagen.' : null}
        deleteLabel="Einwilligung widerrufen"
        intro=""
      />
    </div>
  )
}
