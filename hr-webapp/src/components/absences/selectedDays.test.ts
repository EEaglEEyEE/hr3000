import { describe, expect, it } from 'vitest'
import { defaultPicked, isoDaysBetween, MAX_SELECTABLE_DAYS, pickedDays } from './selectedDays'

describe('isoDaysBetween', () => {
  it('liefert alle Tage inklusive Anfang und Ende', () => {
    expect(isoDaysBetween('2026-11-23', '2026-11-25')).toEqual(['2026-11-23', '2026-11-24', '2026-11-25'])
  })
  it('liefert einen Tag bei gleichem Anfang und Ende', () => {
    expect(isoDaysBetween('2026-11-23', '2026-11-23')).toEqual(['2026-11-23'])
  })
  it('geht über Monats- und Jahresgrenzen', () => {
    expect(isoDaysBetween('2026-12-30', '2027-01-02')).toEqual(['2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02'])
  })
  it('kennt den 29. Februar', () => {
    expect(isoDaysBetween('2028-02-28', '2028-03-01')).toEqual(['2028-02-28', '2028-02-29', '2028-03-01'])
  })
  it('ist leer bei falscher Reihenfolge, leeren Feldern und zu langem Zeitraum', () => {
    expect(isoDaysBetween('2026-11-25', '2026-11-23')).toEqual([])
    expect(isoDaysBetween('', '2026-11-23')).toEqual([])
    expect(isoDaysBetween('2026-11-23', '')).toEqual([])
    expect(isoDaysBetween('2026-01-01', '2028-01-01')).toEqual([])
  })
  it('erlaubt genau die Höchstzahl an Tagen', () => {
    expect(isoDaysBetween('2026-01-01', '2026-12-31')).toHaveLength(365)
    expect(MAX_SELECTABLE_DAYS).toBe(366)
  })
})

describe('defaultPicked und pickedDays', () => {
  it('hakt Montag bis Freitag vor, Wochenende nicht', () => {
    const week = isoDaysBetween('2026-11-23', '2026-11-29')
    expect(week.map(defaultPicked)).toEqual([true, true, true, true, true, false, false])
  })
  it('eigene Auswahl hat Vorrang vor der Voreinstellung', () => {
    const week = isoDaysBetween('2026-11-23', '2026-11-29')
    const overrides = { '2026-11-24': false, '2026-11-26': false, '2026-11-28': true }
    expect(pickedDays(week, overrides)).toEqual(['2026-11-23', '2026-11-25', '2026-11-27', '2026-11-28'])
  })
  it('liefert nichts, wenn alles abgewählt ist', () => {
    const days = isoDaysBetween('2026-11-23', '2026-11-24')
    expect(pickedDays(days, { '2026-11-23': false, '2026-11-24': false })).toEqual([])
  })
})
