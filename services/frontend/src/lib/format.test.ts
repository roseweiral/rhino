import { describe, expect, it } from 'vitest'
import { formatAge, formatBytes, formatCount } from './format'

describe('formatBytes', () => {
  it('formats zero and negative values as "0 B"', () => {
    expect(formatBytes(0)).toBe('0 B')
    expect(formatBytes(-5)).toBe('0 B')
  })

  it('formats bytes below 1000 with the B unit', () => {
    expect(formatBytes(512)).toBe('512 B')
  })

  it('formats kilobytes as whole numbers', () => {
    expect(formatBytes(842_000)).toBe('842 KB')
  })

  it('formats megabytes with one decimal place', () => {
    expect(formatBytes(18_400_000)).toBe('18.4 MB')
  })

  it('formats gigabytes with one decimal place', () => {
    expect(formatBytes(1_800_000_000)).toBe('1.8 GB')
  })
})

describe('formatCount', () => {
  it('adds thousands separators', () => {
    expect(formatCount(683241)).toBe('683,241')
  })

  it('formats small numbers without separators', () => {
    expect(formatCount(46)).toBe('46')
  })

  it('formats zero as "0"', () => {
    expect(formatCount(0)).toBe('0')
  })
})

describe('formatAge', () => {
  it('formats an age under an hour as minutes only', () => {
    const now = new Date('2026-08-03T18:00:00Z')
    const then = '2026-08-03T17:51:00Z'
    expect(formatAge(then, now)).toBe('9m')
  })

  it('formats an age of an hour or more as hours and minutes', () => {
    const now = new Date('2026-08-03T18:52:00Z')
    const then = '2026-08-03T16:38:00Z'
    expect(formatAge(then, now)).toBe('2h 14m')
  })
})
