import { Effect } from 'effect'
import { resolve } from 'node:path'
import ts from 'typescript'
import { expect, test } from 'vitest'
import { generateConfig } from './generate'
import * as api from './index'
import type { Config, MeterConfig, PolarConfig } from './index'

const meter: MeterConfig = {
  external_id: 'tokens',
  name: 'Tokens',
  filter: {
    conjunction: 'and',
    clauses: [
      { property: 'name', operator: 'eq', value: 'llm.completion' },
      { property: 'inputTokens', operator: 'gte', value: 1000 },
    ],
  },
  aggregation: { func: 'sum', property: 'inputTokens' },
  unit: 'scalar',
}

const clauses = [
  { property: '__proto__', operator: 'eq', value: 'Hellooo aladåb' },
  { property: 'enabled', operator: 'ne', value: false },
  { property: '10', operator: 'gt', value: -2147483648 },
  { property: '2', operator: 'gte', value: 2147483647 },
  { property: 'tokens', operator: 'lt', value: -0 },
  { property: 'tokens', operator: 'lte', value: 10 },
  { property: 'name', operator: 'like', value: '"\\\n` ${notCode}' },
  { property: '', operator: 'not_like', value: '' },
] satisfies MeterConfig['filter']['clauses']

const cases: [string, PolarConfig][] = [
  ['tokens example', { meters: [meter] }],
  ['empty config', { meters: [] }],
  [
    'empty and filter',
    { meters: [{ ...meter, filter: { conjunction: 'and', clauses: [] } }] },
  ],
  [
    'empty or filter',
    { meters: [{ ...meter, filter: { conjunction: 'or', clauses: [] } }] },
  ],
  [
    'all operators and repeated properties',
    { meters: [{ ...meter, filter: { conjunction: 'and', clauses } }] },
  ],
  [
    'or filter without event restriction',
    { meters: [{ ...meter, filter: { conjunction: 'or', clauses } }] },
  ],
  [
    'or filter with event restriction',
    { meters: [{ ...meter, filter: { ...meter.filter, conjunction: 'or' } }] },
  ],
  [
    'nested filter groups',
    {
      meters: [
        {
          ...meter,
          filter: {
            conjunction: 'and',
            clauses: [
              { property: 'name', operator: 'eq', value: 'llm.completion' },
              {
                conjunction: 'or',
                clauses: [
                  { property: 'model', operator: 'eq', value: 'gpt' },
                  { conjunction: 'and', clauses },
                ],
              },
            ],
          },
        },
      ],
    },
  ],
  [
    'all aggregations and custom unit',
    {
      meters: [
        { ...meter, aggregation: { func: 'count' }, unit: 'token' },
        ...(['sum', 'min', 'max', 'avg', 'unique'] as const).map((func) => ({
          ...meter,
          external_id: func,
          aggregation: { func, property: 'token-count' },
          unit: 'custom' as const,
          custom_label: '',
        })),
        {
          ...meter,
          external_id: 'requests',
          unit: 'custom' as const,
          custom_label: 'requests',
          custom_multiplier: 1000,
        },
      ],
    },
  ],
  ['duplicate IDs', { meters: [meter, { ...meter, name: 'Other meter' }] }],
  [
    'numeric ID ordering',
    {
      meters: ['10', '2', '0'].map((external_id) => ({
        ...meter,
        external_id,
      })),
    },
  ],
  [
    'benefits linked to meters',
    {
      meters: [meter],
      benefits: [
        {
          external_id: 'custom_servers',
          type: 'feature_flag',
          description: 'Custom servers',
        },
        {
          external_id: 'included_tokens',
          type: 'meter_credit',
          description: 'Included tokens',
          properties: {
            meter: 'tokens',
            units: 1000,
            rollover: false,
          },
        },
        {
          external_id: 'rollover_tokens',
          type: 'meter_credit',
          description: 'Rollover tokens',
          properties: {
            meter: 'tokens',
            units: 50,
            rollover: true,
          },
        },
      ],
    },
  ],
  ['empty benefits', { meters: [], benefits: [] }],
  [
    'duplicate benefit IDs',
    {
      meters: [],
      benefits: ['First', 'Second'].map((description) => ({
        external_id: 'flag',
        type: 'feature_flag' as const,
        description,
      })),
    },
  ],
  [
    'products with every price type',
    api
      .defineConfig({
        meters: ({ meter }) => ({
          tokens: meter('Tokens').count(),
          calls: meter('Calls').count(),
        }),
        benefits: ({ flag }) => ({ custom_servers: flag('Custom servers') }),
        products: ({ product, free, fixed, seats, units, tier, meter }) => {
          return {
            hobby: product('Hobby')
              .prices(
                free(),
                meter('calls')
                  .flat()
                  .amount(api.perThousand(api.lira(1.5)), api.eur(0.02)),
                meter('tokens').graduated(
                  tier()
                    .max(1_000_000)
                    .amount(
                      api.per(1_000_000_000, api.lira(0.75)),
                      api.per(10, api.eur(0.01)),
                    ),
                  tier().amount(
                    api.per(1_000_000_000_000, api.lira(0.01)),
                    api.perMillion(api.eur(0.03)),
                  ),
                ),
              )
              .recurring('monthly'),
            free_eur: product('Free EUR')
              .prices(fixed().amount(api.eur(0)))
              .once(),
            lifetime: product('Lifetime')
              .prices(fixed().amount(api.usd(99), api.eur(95)))
              .once(),
            team: product('Team')
              .prices(
                seats()
                  .graduated(
                    tier().max(5).amount(api.usd(20), api.eur(18)),
                    tier().amount(api.usd(15), api.eur(14)),
                  )
                  .min(3)
                  .max(50),
                meter('tokens')
                  .volume(
                    tier()
                      .max(1_000_000)
                      .amount(api.perMillion(api.usd(0.03)), api.eur(0.01)),
                    tier().amount(api.usd(0), api.eur(0)),
                  )
                  .cap(api.usd(500)),
              )
              .recurring(3, 'months')
              .meterCycle('monthly')
              .trial(1, 'month')
              .grants(['custom_servers']),
            starter: product('Starter')
              .prices(
                units()
                  .graduated(
                    tier().included(10),
                    tier().max(20).free(),
                    tier().max(50).amount(api.usd(0.05)),
                    tier().free(),
                  )
                  .label('seat', 'seats'),
                meter('tokens').volume(
                  tier().max(5).amount(api.usd(0)),
                  tier().amount(api.usd(0)),
                ),
              )
              .recurring('yearly')
              .meterCycle(2, 'months'),
            devices: product('Devices')
              .prices(
                units()
                  .flat()
                  .min(2)
                  .amount(api.currency('nok')(50))
                  .max(10)
                  .label('device', 'devices'),
              )
              .recurring('yearly')
              .trial(14, 'days', { requirePaymentMethod: false })
              .description('Billed per device, "yearly".\nCancel anytime.')
              .private(),
          }
        },
      })
      .toJSON(),
  ],
  [
    'metadata on every resource',
    api
      .defineConfig({
        meters: ({ meter }) => ({
          calls: meter('Calls')
            .where(api.eq('name', 'tool_call'))
            .unit('token')
            .metadata({ team: 'search', '"\\\n` ${notCode}': -0 })
            .count(),
        }),
        benefits: ({ flag, credits }) => ({
          custom_servers: flag('Custom servers').metadata({ limit: 5 }),
          tool_calls: credits('Tool calls')
            .meter('calls')
            .units(100)
            .rollover()
            .metadata({ visible: true, ratio: 0.5 }),
        }),
        products: ({ product, free }) => ({
          pro: product('Pro')
            .prices(free())
            .recurring('monthly')
            .grants(['custom_servers'])
            .metadata({ ['__proto__']: 'pro', constructor: 'x' }),
        }),
      })
      .toJSON(),
  ],
  [
    'custom fields',
    api
      .defineConfig({
        meters: () => ({}),
        customFields: ({ text, number, date, checkbox, select }) => ({
          company: text('Company')
            .label('Company name')
            .help('Your legal name')
            .placeholder('Acme')
            .textarea()
            .minLength(2)
            .maxLength(100)
            .metadata({ source: 'crm' }),
          employees: number('Employees').min(1).max(100000),
          start: date('Start date').min('2026-01-01').max('2027-06-30'),
          terms: checkbox('Terms').label('I accept the terms'),
          'team-size': select('Team size', {
            small: '1-10',
            '"\\\n` ${notCode}': 'Large',
          }).placeholder('Pick one'),
          '10': select('Tens', [
            ['20', 'Twenty'],
            ['10', 'Ten'],
          ]),
        }),
        products: ({ product, free }) => ({
          pro: product('Pro')
            .prices(free())
            .recurring('monthly')
            .customFields((optional) => ['terms', optional('team-size')]),
          tens: product('Tens')
            .prices(free())
            .once()
            .customFields(['team-size', '10']),
        }),
      })
      .toJSON(),
  ],
  [
    'exported custom fields of every type',
    {
      meters: [],
      custom_fields: [
        {
          type: 'text',
          slug: 'company',
          name: 'Company',
          properties: {
            form_label: 'Company name',
            form_help_text: 'Your legal name',
            form_placeholder: 'Acme',
            textarea: true,
            min_length: 0,
            max_length: 100,
          },
          metadata: { source: 'crm' },
        },
        {
          type: 'number',
          slug: 'employees',
          name: 'Employees',
          properties: { form_placeholder: '10', ge: -5, le: 2147483647 },
        },
        {
          type: 'date',
          slug: 'start',
          name: 'Start',
          properties: { ge: 1767261600, le: 1798761599 },
        },
        {
          type: 'date',
          slug: 'birthday',
          name: 'Birthday',
          properties: { ge: -86400, le: 0 },
        },
        {
          type: 'checkbox',
          slug: 'terms',
          name: 'Terms',
          properties: {
            form_label: 'I accept the terms',
            form_placeholder: 'Tick to accept',
          },
        },
        {
          type: 'select',
          slug: 'size',
          name: 'Size',
          properties: {
            form_placeholder: 'Pick one',
            options: [
              { value: 'small', label: '1-10' },
              { value: 'large', label: '11+' },
            ],
          },
        },
      ],
      products: [
        {
          external_id: 'pro',
          name: 'Pro',
          recurring_interval: 'month',
          recurring_interval_count: 1,
          prices: [
            { amount_type: 'fixed', price_currency: 'usd', price_amount: 1000 },
          ],
          benefits: [],
          custom_fields: [
            { field: 'size', required: false },
            { field: 'terms', required: true },
            { field: 'company', required: true },
            { field: 'employees', required: false },
            { field: 'start', required: false },
            { field: 'birthday', required: true },
          ],
        },
      ],
    },
  ],
  [
    'private resources',
    api
      .defineConfig({
        meters: ({ meter }) => ({ calls: meter('Calls').count() }),
        benefits: ({ flag, credits }) => ({
          beta: flag('Beta').private(),
          calls: credits('Calls').meter('calls').units(10).private(),
        }),
        products: ({ product, free }) => ({
          pro: product('Pro').prices(free()).recurring('monthly').private(),
        }),
      })
      .toJSON(),
  ],
  [
    'slack channels',
    api
      .defineConfig({
        meters: () => ({}),
        benefits: ({ slackChannel }) => ({
          support: slackChannel('Slack Channel')
            .integration('0d8f6f0c-2f55-4f7a-9d6d-3f1c2a4b5c6d')
            .channel('acme-{customer_name}'),
          community: slackChannel('Community')
            .integration('0d8f6f0c-2f55-4f7a-9d6d-3f1c2a4b5c6d')
            .channel("it's-{customer_name}")
            .publicChannel()
            .welcome('Welcome!\nSay hi')
            .keepOnRevoke()
            .invite('U1', 'U2')
            .metadata({ tier: 4 }),
        }),
      })
      .toJSON(),
  ],
  [
    'deprecated meters, benefits and products',
    api
      .defineConfig({
        meters: ({ meter }) => ({
          apples: meter('Apples').unit('token').deprecated().count(),
        }),
        benefits: ({ flag, credits }) => ({
          beta: flag('Beta').deprecated(),
          apples: credits('Apples').meter('apples').units(10).deprecated(),
        }),
        products: ({ product, meter }) => ({
          legacy: product('Legacy')
            .prices(meter('apples').flat().amount(api.usd(0.01)))
            .recurring('monthly')
            .grants(['beta', 'apples'])
            .deprecated(),
        }),
      })
      .toJSON(),
  ],
  [
    'special IDs and strings',
    {
      meters: [
        ['constructor', '__proto__'],
        ['toString', 'constructor'],
        ['a.b:c', '"\\\n` ${notCode}'],
      ].map(([external_id = '', text = '']) => ({
        ...meter,
        external_id,
        name: text,
        aggregation: { func: 'sum', property: text },
        unit: 'custom',
        custom_label: text,
      })),
    },
  ],
]

test.each(cases)(
  'round-trips %s through executable generated code',
  async (_, config) => {
    const source = await Effect.runPromise(generateConfig(config))
    const compiled = ts.transpileModule(source, {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
      },
    })
    const exports: { default?: Config } = {}
    const require = (specifier: string) => {
      expect(specifier).toBe('@polar-sh/config')
      return api
    }
    new Function('require', 'exports', compiled.outputText)(require, exports)
    expect(exports.default?.toJSON()).toEqual(config)
  },
)

test('generated modules typecheck against the public API', async () => {
  const sources = new Map(
    await Promise.all(
      cases.map(
        async ([, config], index) =>
          [
            resolve(import.meta.dirname, `generated-${index}.ts`),
            (await Effect.runPromise(generateConfig(config))).replace(
              "from '@polar-sh/config'",
              "from './index'",
            ),
          ] as const,
      ),
    ),
  )
  const options: ts.CompilerOptions = {
    strict: true,
    exactOptionalPropertyTypes: true,
    noUncheckedIndexedAccess: true,
    noEmit: true,
    skipLibCheck: true,
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext,
    moduleResolution: ts.ModuleResolutionKind.Bundler,
  }
  const host = ts.createCompilerHost(options)
  const getSourceFile = host.getSourceFile.bind(host)
  host.getSourceFile = (
    fileName,
    languageVersion,
    onError,
    shouldCreateNewSourceFile,
  ) => {
    const source = sources.get(fileName)
    return source === undefined
      ? getSourceFile(
          fileName,
          languageVersion,
          onError,
          shouldCreateNewSourceFile,
        )
      : ts.createSourceFile(fileName, source, languageVersion, true)
  }
  const program = ts.createProgram([...sources.keys()], options, host)
  const diagnostics = ts
    .getPreEmitDiagnostics(program)
    .map((diagnostic) =>
      ts.flattenDiagnosticMessageText(diagnostic.messageText, '\n'),
    )
  expect(diagnostics).toEqual([])
}, 30_000)

test('renders a Slack channel exported without a welcome message', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      meters: [],
      benefits: [
        {
          type: 'slack_shared_channel',
          external_id: 'support',
          description: 'Support',
          properties: {
            slack_integration_id: '0d8f6f0c-2f55-4f7a-9d6d-3f1c2a4b5c6d',
            channel_name_template: 'acme-{customer_name}',
            private: true,
            archive_on_revoke: true,
            team_invitees: [],
          },
        },
      ],
    }),
  )
  expect(source).toContain(".channel('acme-{customer_name}'),")
  expect(source).not.toContain('.welcome(')
})

test('renders free tiers with free() and included()', async () => {
  const source = await Effect.runPromise(
    generateConfig(
      api
        .defineConfig({
          meters: () => ({}),
          products: ({ product, seats, tier }) => ({
            team: product('Team')
              .prices(
                seats().graduated(
                  tier().included(3),
                  tier().max(10).amount(api.usd(1)),
                  tier().max(20).free(),
                  tier().amount(api.usd(0.5)),
                ),
              )
              .recurring('monthly'),
          }),
        })
        .toJSON(),
    ),
  )
  expect(source).toContain('tier().included(3),')
  expect(source).toContain('tier().max(20).free(),')
})

test('renders the tax behavior of a price', async () => {
  const source = await Effect.runPromise(
    generateConfig(
      api
        .defineConfig({
          meters: () => ({}),
          products: ({ product, fixed, units, tier }) => ({
            pro: product('Pro')
              .prices(
                fixed().amount(api.usd(10), api.eur(9)).tax('inclusive'),
                units()
                  .graduated(tier().amount(api.usd(1), api.eur(1)))
                  .tax('exclusive'),
              )
              .recurring('monthly'),
          }),
        })
        .toJSON(),
    ),
  )
  expect(source).toContain(
    "fixed().amount(usd(10), eur(9))\n          .tax('inclusive'),",
  )
  expect(source).toContain(".tax('exclusive'),")
})

test('keeps prices with different tax behaviors in separate builder calls', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      meters: [],
      products: [
        {
          external_id: 'pro',
          name: 'Pro',
          recurring_interval: 'month',
          recurring_interval_count: 1,
          prices: [
            {
              amount_type: 'fixed',
              price_currency: 'usd',
              price_amount: 1000,
              tax_behavior: 'inclusive',
            },
            { amount_type: 'fixed', price_currency: 'eur', price_amount: 900 },
          ],
          benefits: [],
        },
      ],
    }),
  )
  expect(source).toContain(
    "fixed().amount(usd(10))\n          .tax('inclusive'),",
  )
  expect(source).toContain('fixed().amount(eur(9)),')
})

test('renders free volume tiers without included()', async () => {
  const source = await Effect.runPromise(
    generateConfig(
      api
        .defineConfig({
          meters: () => ({}),
          products: ({ product, seats, tier }) => ({
            team: product('Team')
              .prices(
                seats().volume(
                  tier().max(3).free(),
                  tier().amount(api.usd(100)),
                ),
              )
              .recurring('monthly'),
          }),
        })
        .toJSON(),
    ),
  )
  expect(source).toContain('tier().max(3).free(),')
  expect(source).not.toContain('included(')
})

test('generates rates padded with trailing zeros', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      meters: [meter],
      products: [
        {
          external_id: 'pro',
          name: 'Pro',
          recurring_interval: 'month',
          recurring_interval_count: 1,
          prices: [
            {
              amount_type: 'metered_unit',
              price_currency: 'usd',
              meter: 'tokens',
              unit_amount: '10000.000000000000',
            },
          ],
          benefits: [],
        },
      ],
    }),
  )
  expect(source).toContain('.amount(usd(100))')
})

test('rejects rates with more digits than whole amounts can hold', async () => {
  await expect(
    Effect.runPromise(
      generateConfig({
        meters: [meter],
        products: [
          {
            external_id: 'pro',
            name: 'Pro',
            recurring_interval: 'month',
            recurring_interval_count: 1,
            prices: [
              {
                amount_type: 'metered_unit',
                price_currency: 'usd',
                meter: 'tokens',
                unit_amount: '123456.000000000001',
              },
            ],
            benefits: [],
          },
        ],
      }),
    ),
  ).rejects.toThrow('too many digits')
})

test('rejects invalid input before generating code', async () => {
  await expect(
    Effect.runPromise(
      generateConfig({
        meters: [{ ...meter, filter: { conjunction: 'qwe', clauses: [] } }],
      }),
    ),
  ).rejects.toThrow()
})

test('groups interleaved currencies into one builder call per price', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      meters: [],
      products: [
        {
          external_id: 'pro',
          name: 'Pro',
          recurring_interval: 'month',
          recurring_interval_count: 1,
          prices: [
            { amount_type: 'fixed', price_currency: 'usd', price_amount: 100 },
            {
              amount_type: 'seat_based',
              price_currency: 'usd',
              tiers: { type: 'volume', tiers: [{ unit_amount: '10' }] },
            },
            { amount_type: 'fixed', price_currency: 'eur', price_amount: 90 },
            {
              amount_type: 'seat_based',
              price_currency: 'eur',
              tiers: { type: 'volume', tiers: [{ unit_amount: '9' }] },
            },
          ],
          benefits: [],
        },
      ],
    }),
  )
  expect(source).toContain('fixed().amount(usd(1), eur(0.9))')
  expect(source).toContain('.amount(usd(0.1), eur(0.09))')
})

test('leaves empty metadata out of the generated code', async () => {
  const source = await Effect.runPromise(
    generateConfig({ meters: [{ ...meter, metadata: {} }] }),
  )
  expect(source).not.toContain('.metadata(')
})

test('renders settings as an object literal, a group per line', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      settings: {
        payments: { currency: 'eur', tax: 'location' },
        subscriptions: {
          proration_behavior: 'invoice',
          prevent_trial_abuse: true,
          benefit_revocation_grace_period: 0,
        },
        customer_portal: { allow_pausing: true },
        customer_notifications: {
          send_order_confirmation: false,
          send_card_expiring: false,
        },
      },
      meters: [],
    }),
  )
  expect(source).toContain(
    [
      '  settings: {',
      "    payments: { currency: 'eur', tax: 'location' },",
      "    subscriptions: { prorationBehavior: 'invoice', benefitRevocationGracePeriod: 'immediately', preventTrialAbuse: true },",
      '    customerPortal: { allowPausing: true },',
      '    customerNotifications: { sendOrderConfirmation: false, sendCardExpiring: false },',
      '  },',
    ].join('\n'),
  )
})

test('renders settings without any setting as an empty object', async () => {
  const source = await Effect.runPromise(
    generateConfig({ settings: {}, meters: [] }),
  )
  expect(source).toContain('  settings: {},\n')
})

test('renders the subscription settings an organization exports', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      settings: {
        payments: { currency: 'usd', tax: 'location' },
        subscriptions: {
          allow_multiple_subscriptions: false,
          proration_behavior: 'prorate',
          benefit_revocation_grace_period: 7,
          trial_ended_reactivation_period: 14,
          prevent_trial_abuse: false,
        },
      },
      meters: [],
    }),
  )
  expect(source).toContain("prorationBehavior: 'prorate'")
  expect(source).toContain("benefitRevocationGracePeriod: '7 days'")
  expect(source).toContain("trialEndedReactivationPeriod: '14 days'")
})

test('renders date bounds as a day at UTC midnight, else as the exact time', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      meters: [],
      custom_fields: [
        {
          type: 'date',
          slug: 'start',
          name: 'Start',
          properties: { ge: 1767225600, le: 1798761599 },
        },
      ],
    }),
  )
  expect(source).toContain(".min('2026-01-01')")
  expect(source).toContain(".max('2026-12-31T23:59:59Z')")
})

test('renders a checkbox placeholder', async () => {
  const source = await Effect.runPromise(
    generateConfig({
      meters: [],
      custom_fields: [
        {
          type: 'checkbox',
          slug: 'terms',
          name: 'Terms',
          properties: { form_placeholder: 'Tick to accept' },
        },
      ],
    }),
  )
  expect(source).toContain(".placeholder('Tick to accept')")
})
