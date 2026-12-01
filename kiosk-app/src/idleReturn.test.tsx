/** Zurück zur Namensliste nach 30 Sekunden ohne Eingabe. */
import { act, render } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { IDLE_RETURN_MS, useIdleReturn } from './idleReturn'

function Probe({ active, onIdle, ms }: { active: boolean; onIdle: () => void; ms?: number }) {
  useIdleReturn(active, onIdle, ms)
  return null
}

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('useIdleReturn', () => {
  it('hat 30 Sekunden als Standard', () => {
    expect(IDLE_RETURN_MS).toBe(30_000)
  })

  it('meldet nach der Untätigkeit genau einmal', () => {
    const onIdle = vi.fn()
    render(<Probe active onIdle={onIdle} />)
    act(() => vi.advanceTimersByTime(29_999))
    expect(onIdle).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(1))
    expect(onIdle).toHaveBeenCalledTimes(1)
    act(() => vi.advanceTimersByTime(60_000))
    expect(onIdle).toHaveBeenCalledTimes(1)
  })

  it('startet bei jeder Eingabe neu zu zählen', () => {
    const onIdle = vi.fn()
    render(<Probe active onIdle={onIdle} ms={1000} />)
    for (const type of ['pointerdown', 'keydown', 'touchstart']) {
      act(() => vi.advanceTimersByTime(900))
      act(() => {
        window.dispatchEvent(new Event(type))
      })
    }
    act(() => vi.advanceTimersByTime(900))
    expect(onIdle).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(100))
    expect(onIdle).toHaveBeenCalledTimes(1)
  })

  it('tut nichts, solange es nicht aktiv ist', () => {
    const onIdle = vi.fn()
    render(<Probe active={false} onIdle={onIdle} ms={1000} />)
    act(() => vi.advanceTimersByTime(10_000))
    expect(onIdle).not.toHaveBeenCalled()
  })

  it('hört beim Verlassen der Seite auf (kein Aufruf nach dem Abmelden)', () => {
    const onIdle = vi.fn()
    const { rerender, unmount } = render(<Probe active onIdle={onIdle} ms={1000} />)
    act(() => vi.advanceTimersByTime(500))
    rerender(<Probe active={false} onIdle={onIdle} ms={1000} />)
    act(() => vi.advanceTimersByTime(5000))
    expect(onIdle).not.toHaveBeenCalled()
    rerender(<Probe active onIdle={onIdle} ms={1000} />)
    unmount()
    act(() => vi.advanceTimersByTime(5000))
    expect(onIdle).not.toHaveBeenCalled()
  })

  it('ruft immer die neueste Funktion auf', () => {
    const first = vi.fn()
    const second = vi.fn()
    const { rerender } = render(<Probe active onIdle={first} ms={1000} />)
    rerender(<Probe active onIdle={second} ms={1000} />)
    act(() => vi.advanceTimersByTime(1000))
    expect(first).not.toHaveBeenCalled()
    expect(second).toHaveBeenCalledTimes(1)
  })
})
