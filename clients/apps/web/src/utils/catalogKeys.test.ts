import { describe, expect, it } from 'vitest'
import { CatalogKeyRow, keyErrors, suggestKeys } from './catalogKeys'

const row = (
  resource: CatalogKeyRow['resource'],
  id: string,
  name: string,
  externalId: string | null = null,
): CatalogKeyRow => ({ resource, id, name, externalId })

describe('suggestKeys', () => {
  it('slugs names and numbers the ones already taken for that resource', () => {
    expect(
      suggestKeys([
        row('product', 'a', 'Pro', 'pro'),
        row('product', 'b', 'Pro'),
        row('product', 'c', 'Pro'),
        row('benefit', 'd', 'Pro'),
        row('meter', 'e', 'Crédits d’API'),
        row('meter', 'f', '日本語'),
      ]),
    ).toEqual({
      'product:b': 'pro_2',
      'product:c': 'pro_3',
      'benefit:d': 'pro',
      'meter:e': 'credits_d_api',
      'meter:f': 'meter',
    })
  })
})

describe('keyErrors', () => {
  it('flags invalid keys and keys used twice by the same resource', () => {
    const rows = [
      row('product', 'a', 'Pro', 'pro'),
      row('product', 'b', 'Pro'),
      row('product', 'c', 'Team'),
      row('benefit', 'd', 'Pro'),
    ]
    const errors = keyErrors(rows, {
      'product:b': 'pro',
      'product:c': 'team plan',
      'benefit:d': 'pro',
    })
    expect(Object.keys(errors)).toEqual(['product:b', 'product:c'])
  })
})
