import { describe, expect, it } from 'vitest'
import {
  formatLondonDateTime,
  formatLondonRange,
  formatUtcDateTime,
  getDefaultLondonRangeInputs,
  londonInputsToUtcIso,
  utcIsoToLondonInputs,
} from './londonTime'

describe('londonInputsToUtcIso', () => {
  it('converts a BST (UTC+1) London date/time to UTC', () => {
    // 4 August is deep in British Summer Time.
    expect(londonInputsToUtcIso('2026-08-04', '16:40')).toBe('2026-08-04T15:40:00Z')
  })

  it('converts a GMT (UTC+0) London date/time to UTC unchanged', () => {
    // 4 January is outside BST.
    expect(londonInputsToUtcIso('2026-01-04', '16:40')).toBe('2026-01-04T16:40:00Z')
  })

  it('round-trips through utcIsoToLondonInputs', () => {
    const utcIso = londonInputsToUtcIso('2026-08-04', '16:40')
    const back = utcIsoToLondonInputs(utcIso)
    expect(back).toEqual({ date: '2026-08-04', time: '16:40' })
  })
})

describe('formatLondonDateTime', () => {
  it('formats a UTC instant as London local date and time', () => {
    expect(formatLondonDateTime('2026-08-04T15:40:00Z')).toBe('4 August 2026, 16:40')
  })

  it('formats correctly outside BST', () => {
    expect(formatLondonDateTime('2026-01-04T16:40:00Z')).toBe('4 January 2026, 16:40')
  })
})

describe('formatLondonRange', () => {
  it('matches the task spec example format', () => {
    expect(formatLondonRange('2026-08-04T15:40:00Z', '2026-08-04T15:50:00Z')).toBe(
      '4 August 2026, 16:40 to 16:50',
    )
  })
})

describe('formatUtcDateTime', () => {
  it('formats the original UTC timestamp with a UTC label', () => {
    expect(formatUtcDateTime('2026-08-04T15:40:05Z')).toBe('4 August 2026, 15:40:05 UTC')
  })
})

describe('getDefaultLondonRangeInputs', () => {
  it('returns a ten-minute range ending at the given instant', () => {
    const now = new Date('2026-08-04T15:50:00Z')
    const result = getDefaultLondonRangeInputs(now)
    expect(result).toEqual({
      startDate: '2026-08-04',
      startTime: '16:40',
      endDate: '2026-08-04',
      endTime: '16:50',
    })
  })

  it('handles a range that crosses midnight London time', () => {
    const now = new Date('2026-08-04T22:55:00Z') // 23:55 London (BST)
    const result = getDefaultLondonRangeInputs(now)
    expect(result.startDate).toBe('2026-08-04')
    expect(result.startTime).toBe('23:45')
    expect(result.endDate).toBe('2026-08-04')
    expect(result.endTime).toBe('23:55')
  })
})
