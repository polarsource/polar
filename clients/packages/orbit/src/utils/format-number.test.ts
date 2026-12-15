import { describe, expect, it } from 'vitest'

import { formatNumber } from './format-number'

describe('formatNumber', () => {
  it('groups digits by default', () => {
    expect(formatNumber(3290033)).toBe('3,290,033')
  })

  it('shortens with compact', () => {
    expect(formatNumber(3290033, 'compact')).toBe('3.3M')
  })

  it('parses numeric strings', () => {
    expect(formatNumber('48200')).toBe('48,200')
  })

  it('returns non-numeric input unchanged', () => {
    expect(formatNumber('n/a', 'compact')).toBe('n/a')
  })
  it('returns blank strings unchanged', () => {
    expect(formatNumber('')).toBe('')
    expect(formatNumber('  ')).toBe('  ')
  })

  it('keeps digits beyond double precision in numeric strings', () => {
    expect(formatNumber('9007199254740993')).toBe('9,007,199,254,740,993')
    expect(formatNumber('0.12345678901234567890')).toBe('0.123')
  })
})
