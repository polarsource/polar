import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { isMeterSelectableForNewUsage, isUniqueMeter } from './uniqueMeters'

const makeMeter = (
  id: string,
  aggregation: schemas['Meter']['aggregation'],
): schemas['Meter'] => ({ id, aggregation }) as schemas['Meter']

const countMeter = makeMeter('count-meter', { func: 'count' })
const uniqueMeter = makeMeter('unique-meter', {
  func: 'unique',
  property: 'user_id',
})

describe('isUniqueMeter', () => {
  it('detects unique aggregations only', () => {
    expect(isUniqueMeter(uniqueMeter)).toBe(true)
    expect(isUniqueMeter(countMeter)).toBe(false)
  })
})

describe('isMeterSelectableForNewUsage', () => {
  it('allows meters that are not unique', () => {
    expect(isMeterSelectableForNewUsage(countMeter, null)).toBe(true)
  })

  it('rejects a unique meter that is not already selected', () => {
    expect(isMeterSelectableForNewUsage(uniqueMeter, null)).toBe(false)
    expect(isMeterSelectableForNewUsage(uniqueMeter, 'other-meter')).toBe(false)
  })

  it('keeps an already selected unique meter', () => {
    expect(isMeterSelectableForNewUsage(uniqueMeter, 'unique-meter')).toBe(true)
  })
})
