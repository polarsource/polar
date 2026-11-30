import { describe, expect, test } from 'vitest'
import type { LoadedConfig } from '@/schemas/BillingConfig'
import { planMarkdown } from '@/utils/billing-config/markdown'

const source = '{\n  "meters": []\n}'

const config: LoadedConfig = {
  file: 'polar.json',
  source,
  input: JSON.parse(source),
  generated: false,
}

const acme = {
  id: 'org-1',
  name: 'Acme_Inc',
  slug: 'acme',
  environment: 'sandbox' as const,
}

const fixed = (price_amount: number) => ({
  amount_type: 'fixed',
  price_currency: 'usd',
  price_amount,
})

const entries = [
  {
    section: 'meters',
    id: 'tool_call',
    action: 'updated' as const,
    diff: [{ field: 'name', before: 'Tool calls', after: 'Tool calls V2' }],
  },
  {
    section: 'benefits',
    id: 'spare',
    action: 'unchanged' as const,
    diff: [],
  },
  {
    section: 'products',
    id: 'team',
    action: 'created' as const,
    diff: [
      { field: 'name', before: null, after: 'Team' },
      { field: 'recurring_interval', before: null, after: 'month' },
      { field: 'recurring_interval_count', before: null, after: 1 },
      { field: 'prices', before: null, after: [fixed(4900)] },
      { field: 'description', before: null, after: null },
    ],
  },
  {
    section: 'products',
    id: 'pro',
    action: 'updated' as const,
    diff: [
      { field: 'visibility', before: null, after: 'public' },
      { field: 'prices', before: [fixed(1900)], after: [fixed(2900)] },
    ],
  },
]

describe('planMarkdown', () => {
  test('titles, notes the target and diffs each changed section', () => {
    expect(planMarkdown(config, acme, { entries, issues: [] })).toBe(
      [
        '## Polar billing config changed',
        '',
        '> [!NOTE]',
        "> Publishing the config in this pull request changes billing for **Acme\\_Inc** in sandbox. Review every change below before it's published.",
        '',
        '| Organization | Environment | Config | Changes |',
        '| --- | --- | --- | --- |',
        '| Acme\\_Inc | sandbox | `polar.json` | 2 to change, 1 to add, 1 unchanged |',
        '',
        '#### Meters',
        '',
        '```diff',
        '  tool_call',
        '-   name  "Tool calls"',
        '+   name  "Tool calls V2"',
        '```',
        '',
        '#### Products',
        '',
        '```diff',
        '+ team',
        '+   name          "Team"',
        '+   recurrence    per month',
        '+   prices (USD)  $49',
        '  pro',
        '+   visibility    "public"',
        '-   prices (USD)  $19',
        '+   prices (USD)  $29',
        '```',
      ].join('\n'),
    )
  })

  test('adds the catalog change to the summary table', () => {
    expect(
      planMarkdown(config, acme, {
        entries,
        catalog: { before: { name: 'v1' }, name: 'Spring_pricing' },
        issues: [],
      }),
    ).toContain(
      [
        '| Organization | Environment | Config | Changes | Catalog |',
        '| --- | --- | --- | --- | --- |',
        '| Acme\\_Inc | sandbox | `polar.json` | 2 to change, 1 to add, 1 unchanged | v1 (live) → Spring\\_pricing (draft) |',
      ].join('\n'),
    )
  })

  test('notes an unpublished draft under the target', () => {
    expect(
      planMarkdown(
        config,
        acme,
        { entries, issues: [] },
        {
          live: null,
          draft: { id: 'cat-draft', name: 'v1', drift: [], conflicts: [] },
        },
      ),
    ).toContain(
      [
        "> Publishing the config in this pull request changes billing for **Acme\\_Inc** in sandbox. Review every change below before it's published.",
        '>',
        '> These changes are saved in a draft.',
        '',
      ].join('\n'),
    )
  })

  test('warns that the draft has changes the config does not', () => {
    expect(
      planMarkdown(
        config,
        acme,
        { entries: [entries[1]!], issues: [] },
        {
          live: { id: 'cat-live', name: 'v3' },
          draft: {
            id: 'cat-draft',
            name: null,
            drift: [entries[0]!],
            conflicts: [
              {
                section: entries[0]!.section,
                id: entries[0]!.id,
                action: 'updated',
                diff: [],
              },
            ],
          },
        },
      ),
    ).toContain(
      [
        '> [!WARNING]',
        "> The unpublished draft of **Acme\\_Inc** in sandbox has changes this config doesn't. `polar config draft` stops until they are in the file or discarded with `--force`.",
        '',
      ].join('\n'),
    )
  })

  test('warns about a draft conflict when the config has changes of its own', () => {
    expect(
      planMarkdown(
        config,
        acme,
        { entries, issues: [] },
        {
          live: { id: 'cat-live', name: 'v3' },
          draft: {
            id: 'cat-draft',
            name: null,
            drift: [],
            conflicts: [
              { section: 'benefits', id: 'spare', action: 'updated', diff: [] },
            ],
          },
        },
      ),
    ).toContain(
      "> [!WARNING]\n> The unpublished draft of **Acme\\_Inc** in sandbox has changes this config doesn't.",
    )
  })

  test('has nothing to say when the plan changes nothing and has no errors', () => {
    expect(
      planMarkdown(config, acme, {
        entries: [entries[1]!],
        issues: [
          {
            severity: 'warning',
            code: 'unknown_event',
            path: 'meters',
            message: 'No events yet',
            location: { line: 2, column: 3, length: 8 },
          },
        ],
      }),
    ).toBeUndefined()
  })

  test('cautions and ends with the problems when the config has errors', () => {
    const output = planMarkdown(config, acme, {
      entries: [],
      issues: [
        {
          severity: 'error',
          code: 'meter_locked',
          path: 'meters',
          message: 'Locked',
          location: { line: 2, column: 3, length: 8 },
        },
      ],
    })
    expect(output).toContain(
      "> [!CAUTION]\n> `polar.json` can't be saved to the draft",
    )
    expect(output).toMatch(/#### Problems\n\n```\n.*Error:.*\n```$/s)
  })

  test('ends with one note instead of problems when entries get new IDs', () => {
    const output = planMarkdown(config, acme, {
      entries,
      issues: [
        {
          severity: 'warning',
          code: 'new_version_id',
          path: 'products.pro',
          message: 'Publishing gives products.pro a new ID.',
          cause: 'price changed',
        },
      ],
    })
    expect(output).toMatch(
      /```\n\n_Changed products, benefits and meters get new IDs; use external IDs\._$/,
    )
    expect(output).not.toContain('#### Problems')
  })

  test('fences a block with more backticks than it contains', () => {
    const output = planMarkdown(config, acme, {
      entries: [
        {
          section: 'meters',
          id: 'tool_call',
          action: 'updated',
          diff: [{ field: 'name', before: 'a', after: '```' }],
        },
      ],
      issues: [],
    })
    expect(output).toContain('````diff\n')
    expect(output).toContain('\n````')
  })

  test('gives a section it does not know a heading of its own', () => {
    const output = planMarkdown(config, acme, {
      entries: [
        {
          section: 'checkout_links',
          id: 'promo',
          action: 'created',
          diff: [{ field: 'label', before: null, after: 'Promo' }],
        },
      ],
      issues: [],
    })
    expect(output).toContain(
      [
        '#### Checkout links',
        '',
        '```diff',
        '+ promo',
        '+   label  "Promo"',
        '```',
      ].join('\n'),
    )
  })

  test('diffs a multi-line value line by line', () => {
    const tiered = (amount: string) => [
      {
        amount_type: 'seat_based',
        price_currency: 'usd',
        tiers: {
          type: 'graduated',
          tiers: [
            { bound: 5, unit_amount: amount },
            { bound: null, unit_amount: '1500' },
          ],
        },
        minimum_units: 1,
      },
    ]
    const output = planMarkdown(config, acme, {
      entries: [
        {
          section: 'products',
          id: 'team',
          action: 'updated',
          diff: [
            { field: 'prices', before: tiered('2000'), after: tiered('2500') },
          ],
        },
      ],
      issues: [],
    })
    expect(output).toContain(
      [
        '  team',
        '    prices (USD per seat)',
        '      graduated',
        '-     1–5  $20',
        '+     1–5  $25',
        '      6+   $15',
      ].join('\n'),
    )
  })

  test('says which updated benefits a product grants', () => {
    const output = planMarkdown(config, acme, {
      entries: [
        { section: 'benefits', id: 'support', action: 'updated', diff: [] },
        {
          section: 'products',
          id: 'pro',
          action: 'updated',
          diff: [
            { field: 'benefits', before: ['support'], after: ['support'] },
          ],
        },
      ],
      issues: [],
    })
    expect(output).toContain(
      ['  pro', '    benefits  support (updated)'].join('\n'),
    )
    expect(output).not.toContain('-   benefits')
  })

  test('says which updated meter a benefit and a product use', () => {
    const properties = { meter: 'tokens', units: 1000, rollover: false }
    const prices = [
      { amount_type: 'metered_unit', meter: 'tokens', unit_amount: '0.1' },
    ]
    const output = planMarkdown(config, acme, {
      entries: [
        {
          section: 'meters',
          id: 'tokens',
          action: 'updated',
          diff: [{ field: 'name', before: 'Tokens', after: 'LLM tokens' }],
        },
        {
          section: 'benefits',
          id: 'credits',
          action: 'updated',
          diff: [
            { field: 'properties', before: properties, after: properties },
          ],
        },
        {
          section: 'products',
          id: 'pro',
          action: 'updated',
          diff: [{ field: 'prices', before: prices, after: prices }],
        },
      ],
      issues: [],
    })
    expect(output).toContain(
      ['  credits', '    meter  tokens (updated)'].join('\n'),
    )
    expect(output).toContain(
      ['  pro', '    meter  tokens (updated)'].join('\n'),
    )
    expect(output).not.toContain('properties')
    expect(output).not.toContain('prices')
  })

  test('diffs settings groups like entries', () => {
    const markdown = planMarkdown(config, acme, {
      entries: [
        {
          section: 'settings',
          id: 'payments',
          action: 'updated',
          diff: [{ field: 'currency', before: 'usd', after: 'eur' }],
        },
      ],
      issues: [],
    })
    expect(markdown).toContain(
      '#### Settings\n\n```diff\n  payments\n-   currency  USD\n+   currency  EUR\n```',
    )
  })
})
