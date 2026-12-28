import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { getScheduledMigrationChange } from './ScheduledMigrationChange'

type Price = schemas['ProductPrice']
type Benefit = schemas['CustomerProduct']['benefits'][number]

const fixed = (amount: number): Price =>
  ({
    amount_type: 'fixed',
    price_amount: amount,
    price_currency: 'usd',
  }) as Price

const metered = (
  meter: string,
  unitAmount: string,
  capAmount: number | null = null,
): Price =>
  ({
    amount_type: 'metered_unit',
    price_currency: 'usd',
    unit_amount: unitAmount,
    cap_amount: capAmount,
    meter: { id: `${meter}-${unitAmount}`, name: meter },
  }) as Price

const benefit = (id: string, description: string): Benefit =>
  ({ id, type: 'custom', description }) as Benefit

const subscription = (
  prices: Price[],
  benefits: Benefit[],
): schemas['CustomerSubscription'] =>
  ({
    currency: 'usd',
    prices,
    product: { id: 'pro-v1', name: 'Pro', benefits },
    pending_update: { product_id: 'pro-v2', catalog_migration_id: 'm-1' },
  }) as schemas['CustomerSubscription']

const product = (
  prices: Price[],
  benefits: Benefit[],
): schemas['CustomerProduct'] =>
  ({
    id: 'pro-v2',
    name: 'Pro',
    prices,
    benefits,
  }) as schemas['CustomerProduct']

describe('getScheduledMigrationChange', () => {
  it('lists changed fixed and metered prices and caps, keyed by meter name', () => {
    const change = getScheduledMigrationChange(
      subscription(
        [
          fixed(4900),
          metered('API calls', '0.2'),
          metered('Builds', '1'),
          metered('Storage', '10', 1000),
        ],
        [],
      ),
      [
        product(
          [
            { ...fixed(1000), price_currency: 'eur' } as Price,
            fixed(5900),
            metered('API calls', '0.15'),
            metered('Builds', '1'),
            metered('Storage', '10', 2000),
          ],
          [],
        ),
      ],
    )

    expect(change.prices.map((price) => price.label)).toEqual([
      'Price',
      'API calls',
      'Storage',
    ])
    expect(change.prices[0].to).toMatchObject({ price_amount: 5900 })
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
