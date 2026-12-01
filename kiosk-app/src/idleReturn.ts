import { useEffect, useRef } from 'react'

/** So lange darf eine Person untätig auf ihrer Seite (Stempelseite, PIN, Einwilligung …) bleiben, bevor das Tablet
 * zur Namensliste zurückkehrt – damit niemand mit der Sitzung eines anderen stempelt. */
export const IDLE_RETURN_MS = 30_000

/** Ruft [onIdle] auf, wenn [active] über [ms] Millisekunden ohne Berührung oder Tastendruck blieb. Jede Eingabe
 * setzt die Zeit zurück; bei [active]=false läuft nichts. */
export function useIdleReturn(active: boolean, onIdle: () => void, ms: number = IDLE_RETURN_MS): void {
  const callback = useRef(onIdle)
  callback.current = onIdle

  useEffect(() => {
    if (!active) return
    let timer = setTimeout(() => callback.current(), ms)
    const reset = () => {
      clearTimeout(timer)
      timer = setTimeout(() => callback.current(), ms)
    }
    const events = ['pointerdown', 'keydown', 'touchstart'] as const
    for (const name of events) window.addEventListener(name, reset, true)
    return () => {
      clearTimeout(timer)
      for (const name of events) window.removeEventListener(name, reset, true)
    }
  }, [active, ms])
}
