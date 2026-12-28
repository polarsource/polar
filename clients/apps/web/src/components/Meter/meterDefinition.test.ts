import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { describeMeter } from './meterDefinition'

const name = (value: string): schemas['FilterClause'] => ({
  property: 'name',
  operator: 'eq',
  value,
})
const amount: schemas['FilterClause'] = {
  property: 'amount',
  operator: 'gt',
  value: 5,
}
const and = (...clauses: schemas['Filter']['clauses']): schemas['Filter'] => ({
  conjunction: 'and',
  clauses,
})
const or = (...clauses: schemas['Filter']['clauses']): schemas['Filter'] => ({
  conjunction: 'or',
  clauses,
})

const summarize = (filter: schemas['Filter']) => {
  const { eventNames, matchesNoEvents, hasMoreConditions } = describeMeter({
    filter,
    aggregation: { func: 'count' },
  })
  return { eventNames, matchesNoEvents, hasMoreConditions }
}

describe('describeMeter', () => {
  it.each([
    ['one name', and(name('a')), ['a'], false, false],
    [
      'names in an OR group',
      and(or(name('a'), name('b'))),
      ['a', 'b'],
      false,
      false,
    ],
    [
      'a name and another condition',
      and(name('a'), amount),
      ['a'],
      false,
      true,
    ],
    ['names combined with AND', and(name('a'), or(name('b'))), [], true, false],
    [
      'names in separate groups',
      and(or(name('a')), or(name('b')), amount),
      [],
      true,
      false,
    ],
    [
      'the same name twice',
      and(name('a'), or(name('a'), name('b'))),
      ['a'],
      false,
      false,
    ],
    [
      'a name ORed with another condition',
      and(or(name('a'), amount)),
      [],
      false,
      true,
    ],
    [
      'an OR root mixing names and conditions',
      or(name('a'), amount),
      [],
      false,
      true,
    ],
    [
      'names split across a nested AND group',
      and(name('a'), and(name('b'), amount)),
      [],
      true,
      false,
    ],
    [
      'a name in a nested AND group',
      and(amount, and(name('a'), amount)),
      ['a'],
      false,
      true,
    ],
    ['an OR root of names', or(name('a'), name('b')), ['a', 'b'], false, false],
  ])('%s', (_, filter, eventNames, matchesNoEvents, hasMoreConditions) => {
    expect(summarize(filter)).toEqual({
      eventNames,
      matchesNoEvents,
      hasMoreConditions,
    })
  })
})
