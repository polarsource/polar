import { describe, expect, test } from 'vitest'
import type { AppliedEntry, LoadedConfig } from '@/schemas/BillingConfig'
import { issues } from '@/services/billing-config/issues'
import { priceJumps } from '@/utils/billing-config/jumps'

const fixed = (price_amount: number) => ({
  amount_type: 'fixed',
  price_currency: 'usd',
  price_amount,
})

const metered = (unit_amount: string) => ({
  amount_type: 'metered_unit',
  price_currency: 'usd',
  meter: 'images',
  unit_amount,
})

const updated = (before: unknown[], after: unknown[]): AppliedEntry => ({
  section: 'products',
  id: 'pro',
  action: 'updated',
  diff: [{ field: 'prices', before, after }],
})

const json = (prices: unknown[]): LoadedConfig => {
  const input = { products: [{ external_id: 'pro', name: 'Pro', prices }] }
  return {
    file: 'polar.config.json',
    source: JSON.stringify(input, null, 2),
    input,
    generated: false,
  }
}

describe('priceJumps', () => {
  test('warns when a JSON metered price is written in dollars', () => {
    const config = json([fixed(1500), metered('0.02')])
    const [issue, ...rest] = issues(
      config,
      priceJumps(config, [
        updated([fixed(1500), metered('2')], [fixed(1500), metered('0.02')]),
      ]),
    )
    expect(rest).toEqual([])
    expect(issue).toMatchObject({
      severity: 'warning',
      code: 'price_jump',
      path: 'products.pro.prices.1.unit_amount',
      message:
        'The USD per images price goes from $0.02 to $0.0002, 100 times lower. Amounts in a JSON config are in cents: 1500 is $15.00.',
      got: '"0.02"',
    })
    expect(
      config.source.split('\n')[(issue?.location?.line ?? 0) - 1],
    ).toContain('"unit_amount": "0.02"')
  })

  test('warns when a TypeScript price is written in cents', () => {
    const source = [
      "import { defineConfig, usd } from '@polar-sh/config'",
      'export default defineConfig({',
      '  products: ({ product, fixed }) => ({',
      "    pro: product('Pro').prices(fixed().amount(usd(1500))).recurring('monthly'),",
      '  }),',
      '})',
    ].join('\n')
    const config: LoadedConfig = {
      file: 'polar.config.ts',
      source,
      input: json([fixed(150000)]).input,
      generated: true,
    }
    const [issue] = issues(
      config,
      priceJumps(config, [updated([fixed(1500)], [fixed(150000)])]),
    )
    expect(issue?.message).toBe(
      "The USD price goes from $15 to $1,500, 100 times higher. Amounts in a TypeScript config are in the currency's main unit: usd(15) is $15.00.",
    )
    expect(issue?.location).toMatchObject({ line: 4, column: 51 })
  })

  test('stays quiet for an ordinary change, a new price and a free plan', () => {
    const config = json([fixed(2900), metered('2')])
    expect(
      priceJumps(config, [
        updated([fixed(1500)], [fixed(2900), metered('2')]),
        updated([fixed(0)], [fixed(2900)]),
        { ...updated([], [fixed(150000)]), action: 'created' },
      ]),
    ).toEqual([])
  })
})
