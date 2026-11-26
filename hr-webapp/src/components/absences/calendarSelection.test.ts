import { describe, expect, it } from 'vitest'
import { dragSelection, isWeekend, toggleDay } from './calendarSelection'

describe('isWeekend', () => {
  it('erkennt Samstag und Sonntag', () => {
    expect(isWeekend('2026-11-28')).toBe(true)
    expect(isWeekend('2026-11-29')).toBe(true)
    expect(isWeekend('2026-11-27')).toBe(false)
    expect(isWeekend('2026-11-30')).toBe(false)
  })
})

describe('toggleDay', () => {
  it('nimmt einen Tag sortiert auf und entfernt ihn wieder', () => {
    expect(toggleDay(['2026-11-25'], '2026-11-23', true)).toEqual(['2026-11-23', '2026-11-25'])
    expect(toggleDay(['2026-11-23', '2026-11-25'], '2026-11-23', false)).toEqual(['2026-11-25'])
  })
  it('doppeltes Aufnehmen erzeugt keinen zweiten Eintrag', () => {
    expect(toggleDay(['2026-11-23'], '2026-11-23', true)).toEqual(['2026-11-23'])
  })
  it('Entfernen eines nicht gewählten Tages ändert nichts', () => {
    expect(toggleDay(['2026-11-23'], '2026-11-24', false)).toEqual(['2026-11-23'])
  })
  it('verändert das übergebene Array nicht', () => {
    const base = ['2026-11-23']
    toggleDay(base, '2026-11-24', true)
    expect(base).toEqual(['2026-11-23'])
  })
})

describe('dragSelection', () => {
  it('wählt Mo bis Mi aus', () => {
    expect(dragSelection([], '2026-11-23', '2026-11-25', true)).toEqual(['2026-11-23', '2026-11-24', '2026-11-25'])
  })
  it('überspringt das Wochenende zwischen den Endpunkten', () => {
    expect(dragSelection([], '2026-11-27', '2026-12-01', true)).toEqual(['2026-11-27', '2026-11-30', '2026-12-01'])
  })
  it('nimmt einen Starttag am Wochenende mit', () => {
    expect(dragSelection([], '2026-11-28', '2026-11-30', true)).toEqual(['2026-11-28', '2026-11-30'])
  })
  it('funktioniert auch rückwärts', () => {
    expect(dragSelection([], '2026-11-25', '2026-11-23', true)).toEqual(['2026-11-23', '2026-11-24', '2026-11-25'])
  })
  it('ein einzelner Tag bleibt ein einzelner Tag', () => {
    expect(dragSelection([], '2026-11-23', '2026-11-23', true)).toEqual(['2026-11-23'])
  })
  it('behält vorherige Auswahl und führt zusammen', () => {
    expect(dragSelection(['2026-11-20', '2026-11-24'], '2026-11-23', '2026-11-25', true)).toEqual([
      '2026-11-20', '2026-11-23', '2026-11-24', '2026-11-25',
    ])
  })
  it('entfernt beim Abwählen nur die Tage im Bereich', () => {
    expect(dragSelection(['2026-11-20', '2026-11-23', '2026-11-24'], '2026-11-23', '2026-11-24', false)).toEqual(['2026-11-20'])
  })
  it('Ziehen zurück zum Start macht die Auswahl wieder kleiner (immer vom Stand vor dem Ziehen aus)', () => {
    const base = ['2026-11-20']
    expect(dragSelection(base, '2026-11-23', '2026-11-25', true)).toHaveLength(4)
    expect(dragSelection(base, '2026-11-23', '2026-11-23', true)).toEqual(['2026-11-20', '2026-11-23'])
  })
})
