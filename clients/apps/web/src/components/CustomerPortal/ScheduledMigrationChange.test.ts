import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { getScheduledMigrationChange } from './ScheduledMigrationChange'

type Price = schemas['ProductPrice']
type Benefit = schemas['CustomerProduct']['benefits'][number]

const fixed = (amount: number): Price =>
  ({ amount_type: 'fixed', price_amount: amount }) as Price

const metered = (meter: string, unitAmount: string): Price =>
  ({
    amount_type: 'metered_unit',
    unit_amount: unitAmount,
    meter: { id: `${meter}-${unitAmount}`, name: meter },
  }) as Price

const benefit = (id: string, description: string): Benefit =>
  ({ id, type: 'custom', description }) as Benefit

const subscription = (
  prices: Price[],
  benefits: Benefit[],
): schemas['CustomerSubscription'] =>
  ({
    prices,
    product: { id: 'pro-v1', name: 'Pro', benefits },
    pending_update: { product_id: 'pro-v2', catalog_migration_id: 'm-1' },
  }) as schemas['CustomerSubscription']

const product = (
  prices: Price[],
  benefits: Benefit[],
  name = 'Pro',
): schemas['CustomerProduct'] =>
  ({ id: 'pro-v2', name, prices, benefits }) as schemas['CustomerProduct']

describe('getScheduledMigrationChange', () => {
  it('lists changed fixed and metered prices, keyed by meter name', () => {
    const change = getScheduledMigrationChange(
      subscription(
        [fixed(4900), metered('API calls', '0.2'), metered('Builds', '1')],
        [],
      ),
      [
        product(
          [fixed(5900), metered('API calls', '0.15'), metered('Builds', '1')],
          [],
        ),
      ],
    )

    expect(change.prices.map((price) => price.label)).toEqual([
      'Price',
      'API calls',
    ])
  })

  it('shows meters that are only on one side', () => {
    const change = getScheduledMigrationChange(
      subscription([fixed(4900), metered('Builds', '1')], []),
      [product([fixed(4900), metered('Storage', '10')], [])],
    )

    expect(
      change.prices.map((price) => [price.label, !!price.from, !!price.to]),
    ).toEqual([
      ['Builds', true, false],
      ['Storage', false, true],
    ])
  })

  it('treats a benefit with a new ID but the same description as unchanged', () => {
    const change = getScheduledMigrationChange(
      subscription(
        [fixed(4900)],
        [benefit('a1', 'Priority support'), benefit('b1', '1,000 API calls')],
      ),
      [
        product(
          [fixed(4900)],
          [benefit('a2', 'Priority support'), benefit('b2', '2,000 API calls')],
        ),
      ],
    )

    expect(change.added.map((b) => b.description)).toEqual(['2,000 API calls'])
    expect(change.removed.map((b) => b.description)).toEqual([
      '1,000 API calls',
    ])
  })

  it('reports a rename', () => {
    const change = getScheduledMigrationChange(
      subscription([fixed(4900)], []),
      [product([fixed(4900)], [], 'Pro Plus')],
    )

    expect(change.nextName).toBe('Pro Plus')
    expect(change.prices).toEqual([])
  })

  it('shows nothing when the new product is not in the portal', () => {
    const change = getScheduledMigrationChange(
      subscription([fixed(4900)], [benefit('a1', 'Priority support')]),
      [],
    )

    expect(change).toEqual({
      nextName: null,
      prices: [],
      added: [],
      removed: [],
    })
  })
})
