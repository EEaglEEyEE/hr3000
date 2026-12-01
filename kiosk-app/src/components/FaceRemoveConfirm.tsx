import type { Employee } from '../api'

/** Rückfrage vor dem Widerruf der Gesichtsprüfung am Tablet: löscht den Merkmalswert endgültig. */
export function FaceRemoveConfirm({
  employee,
  isSubmitting = false,
  onConfirm,
  onCancel,
}: {
  employee: Employee
  isSubmitting?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-6 bg-slate-950 p-6 text-center text-white">
      <h1 className="text-3xl font-semibold">
        {employee.first_name} {employee.last_name}
      </h1>
      <p className="max-w-xl text-2xl">Gesichtsprüfung wirklich widerrufen?</p>
      <p className="max-w-xl text-slate-400">
        Der gespeicherte Merkmalswert wird endgültig gelöscht. Danach stempeln Sie wieder mit PIN oder Chip; neu einrichten
        können Sie die Gesichtsprüfung jederzeit.
      </p>
      <div className="flex gap-4">
        <button
          type="button"
          onClick={onCancel}
          disabled={isSubmitting}
          className="rounded-lg border border-slate-700 px-6 py-3 text-lg text-slate-300"
        >
          Abbrechen
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={isSubmitting}
          className="rounded-lg bg-red-600 px-8 py-3 text-lg font-semibold text-white disabled:opacity-50"
        >
          Ja, widerrufen
        </button>
      </div>
    </div>
  )
}
