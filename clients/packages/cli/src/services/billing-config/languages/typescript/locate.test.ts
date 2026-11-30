import { describe, expect, test } from 'vitest'
import { locateInScript } from '@/services/billing-config/languages/typescript/locate'

const builder = [
  "import { defineConfig, eq } from '@polar-sh/config'",
  '',
  'export default defineConfig({',
  '  meters: ({ meter }) => ({',
  "    tool_calls: meter('Tool Calls')",
  "      .where(eq('name', 'tool_call'))",
  '      .count(),',
  "    'tokens': meter('Tokens')",
  "      .where(eq('name', 'tool_call'))",
  "      .sum('tokens'),",
  '  }),',
  '})',
  '',
].join('\n')

const input = {
  meters: [{ external_id: 'tool_calls' }, { external_id: 'tokens' }],
}

describe('locateInScript', () => {
  test('points at the offending value inside the right entry', () => {
    expect(
      locateInScript(
        builder,
        input,
        ['meters', 1, 'filter', 'clauses', 0, 'value'],
        'tool_call',
      ),
    ).toEqual({ line: 9, column: 25, length: 11 })
  })

  test('points at the builder call for a field without a value', () => {
    expect(
      locateInScript(builder, input, ['meters', 0, 'filter'], undefined),
    ).toEqual({ line: 6, column: 7, length: 7 })
    expect(
      locateInScript(builder, input, ['meters', 1, 'aggregation'], undefined),
    ).toEqual({ line: 10, column: 7, length: 5 })
  })

  test('points at the meter cycle of a product', () => {
    const products = [
      'export default defineConfig({',
      '  products: ({ product, fixed }) => ({',
      "    annual: product('Annual')",
      '      .prices(fixed().amount(usd(10)))',
      "      .recurring('yearly')",
      "      .meterCycle('monthly'),",
      "    quarterly: product('Quarterly')",
      '      .prices(fixed().amount(usd(10)))',
      "      .recurring(3, 'months')",
      "      .meterCycle(2, 'months'),",
      '  }),',
      '})',
    ].join('\n')
    const entries = {
      products: [{ external_id: 'annual' }, { external_id: 'quarterly' }],
    }
    expect(
      locateInScript(
        products,
        entries,
        ['products', 0, 'meter_interval'],
        'month',
      ),
    ).toEqual({ line: 6, column: 7, length: 12 })
    expect(
      locateInScript(
        products,
        entries,
        ['products', 1, 'meter_interval_count'],
        2,
      ),
    ).toEqual({ line: 10, column: 19, length: 1 })
  })

  test('points at a plain object field by its key', () => {
    const plain = [
      'export default {',
      '  meters: [',
      "    { external_id: 'a', name: 1, unit: 'custom' },",
      '  ],',
      '}',
    ].join('\n')
    expect(
      locateInScript(
        plain,
        { meters: [{ external_id: 'a' }] },
        ['meters', 0, 'name'],
        1,
      ),
    ).toEqual({ line: 3, column: 31, length: 1 })
  })

  test('prefers the value after the field over an equal value earlier in the entry', () => {
    const same = [
      'export default defineConfig({',
      '  meters: ({ meter }) => ({',
      "    tool_call: meter('tool_call')",
      "      .where(eq('name', 'tool_call'))",
      '      .count(),',
      '  }),',
      '})',
    ].join('\n')
    expect(
      locateInScript(
        same,
        { meters: [{ external_id: 'tool_call' }] },
        ['meters', 0, 'filter', 'clauses', 0, 'value'],
        'tool_call',
      ),
    ).toEqual({ line: 4, column: 25, length: 11 })
  })

  test('tells repeated external ids apart by their position', () => {
    const repeated = [
      'export default defineConfig({',
      '  meters: ({ meter }) => ([',
      "    ['calls', meter('A').count()],",
      "    ['calls', meter('B').count()],",
      '  ]),',
      '})',
    ].join('\n')
    const input = {
      meters: [{ external_id: 'calls' }, { external_id: 'calls' }],
    }
    expect(
      locateInScript(repeated, input, ['meters', 1, 'external_id'], 'calls'),
    ).toEqual({ line: 4, column: 6, length: 7 })
    expect(locateInScript(repeated, input, ['meters', 0, 'name'], 'A')).toEqual(
      { line: 3, column: 21, length: 3 },
    )
  })

  test('falls back to the entry key, then to nothing', () => {
    expect(
      locateInScript(builder, input, ['meters', 0, 'mystery'], undefined),
    ).toEqual({ line: 5, column: 5, length: 10 })
    expect(
      locateInScript(
        builder,
        { meters: [{ external_id: 'missing' }] },
        ['meters', 0, 'name'],
        undefined,
      ),
    ).toBeUndefined()
    expect(locateInScript(builder, input, ['meters'], undefined)).toEqual({
      line: 4,
      column: 3,
      length: 6,
    })
  })
})

describe('locateInScript with an events section', () => {
  const config = [
    "import { defineConfig } from '@polar-sh/config'",
    '',
    'export default defineConfig({',
    '  events: ({ event }) => ({',
    '    tool_call: event(z.object({ tool: z.string() })),',
    '  }),',
    '  meters: ({ meter, events }) => ({',
    "    tool_call: meter('Tool calls').on(events.tool_call).count(),",
    '  }),',
    '  benefits: ({ credits }) => ({',
    "    tool_calls: credits('Included').meter('tool_call').units(1000),",
    '  }),',
    '  products: ({ product, free }) => ({',
    "    free: product('Free').prices(free()).recurring('monthly').grants(['tool_calls']),",
    '  }),',
    '})',
    '',
  ].join('\n')
  const input = {
    meters: [{ external_id: 'tool_call' }],
    benefits: [{ external_id: 'tool_calls' }],
    products: [{ external_id: 'free', benefits: ['tool_calls'] }],
  }

  test('anchors a meter inside the meters section, not on its event', () => {
    expect(
      locateInScript(
        config,
        input,
        ['meters', 0, 'filter', 'clauses', 0, 'value'],
        'tool_call',
      ),
    ).toEqual({ line: 8, column: 35, length: 4 })
  })

  test('keeps a product inside the products section', () => {
    expect(
      locateInScript(
        config,
        input,
        ['products', 0, 'benefits', 0],
        'tool_calls',
      ),
    ).toEqual({ line: 14, column: 71, length: 12 })
  })
})

describe('locateInScript with destructured helpers', () => {
  const config = [
    "import { defineConfig, usd } from '@polar-sh/config'",
    '',
    'export default defineConfig({',
    '  products: ({ product, free, fixed }) => ({',
    "    free: product('Free').prices(free()).recurring('monthly'),",
    "    pack: product('Pack').prices(fixed().amount(usd(9))),",
    '  }),',
    '})',
    '',
  ].join('\n')
  const input = {
    products: [{ external_id: 'free' }, { external_id: 'pack' }],
  }

  test('anchors a product on its entry, not on a helper with the same name', () => {
    expect(
      locateInScript(config, input, ['products', 0, 'prices'], undefined),
    ).toEqual({ line: 5, column: 26, length: 8 })
  })

  test('finds an amount written in the major unit', () => {
    expect(
      locateInScript(
        config,
        input,
        ['products', 1, 'prices', 0, 'price_amount'],
        900,
      ),
    ).toEqual({ line: 6, column: 53, length: 1 })
  })

  test('points at the prices call when the amount appears twice', () => {
    const twice = config.replace('usd(9)', 'usd(9), eur(9)')
    expect(
      locateInScript(
        twice,
        input,
        ['products', 1, 'prices', 1, 'price_amount'],
        900,
      ),
    ).toEqual({ line: 6, column: 26, length: 8 })
  })

  test('points at the granted benefit', () => {
    const granting = config.replace(
      '.prices(fixed().amount(usd(9))),',
      ".prices(fixed().amount(usd(9))).grants(['support']),",
    )
    expect(
      locateInScript(
        granting,
        input,
        ['products', 1, 'benefits', 0],
        'support',
      ),
    ).toEqual({ line: 6, column: 66, length: 9 })
  })
})

describe('locateInScript with a settings section', () => {
  const config = [
    "import { defineConfig } from '@polar-sh/config'",
    '',
    'export default defineConfig({',
    "  settings: { payments: { tax: 'exclusive', currency: 'eur' } },",
    '  products: ({ product, free }) => ({',
    "    free: product('Free').prices(free()).recurring('monthly'),",
    '  }),',
    '})',
    '',
  ].join('\n')
  const input = {
    settings: { payments: { tax: 'exclusive', currency: 'eur' } },
    products: [{ external_id: 'free' }],
  }

  test('points at the value of a nested setting', () => {
    expect(
      locateInScript(
        config,
        input,
        ['settings', 'payments', 'currency'],
        'eur',
      ),
    ).toEqual({ line: 4, column: 55, length: 5 })
  })

  test('points at the section key for a section-level issue', () => {
    expect(locateInScript(config, input, ['settings'], undefined)).toEqual({
      line: 4,
      column: 3,
      length: 8,
    })
  })

  test('points at the key of a nested setting without a value', () => {
    expect(
      locateInScript(
        config,
        input,
        ['settings', 'payments', 'currency'],
        undefined,
      ),
    ).toEqual({ line: 4, column: 45, length: 8 })
  })

  test('finds custom fields under customFields, by slug', () => {
    const source = [
      "import { defineConfig } from '@polar-sh/config'",
      '',
      'export default defineConfig({',
      '  meters: () => ({}),',
      '  customFields: ({ text, select }) => ({',
      "    company: text('Company'),",
      "    team_size: select('Team size', { small: '1-10' }),",
      '  }),',
      '})',
    ].join('\n')
    const fields = {
      meters: [],
      custom_fields: [{ slug: 'company' }, { slug: 'team_size' }],
    }

    expect(
      locateInScript(source, fields, ['custom_fields', 1, 'name'], undefined),
    ).toEqual({ line: 7, column: 5, length: 9 })
    expect(
      locateInScript(source, fields, ['custom_fields'], undefined),
    ).toEqual({ line: 5, column: 3, length: 12 })
  })
})
