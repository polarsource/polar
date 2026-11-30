import { afterEach, beforeEach, describe, expect, test } from 'vitest'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { BunServices } from '@effect/platform-bun'
import { Effect, FileSystem, Layer } from 'effect'
import type { ActiveOrganization } from '@/schemas/Auth'
import { Auth } from '@/services/auth'
import type { CatalogOptions } from '@/services/billing-config/api'
import { plan } from '@/services/billing-config/plan'
import { loader } from '@/services/billing-config/load'
import { authenticatedClient } from '@/services/client'
import { fakeHttp } from '@/utils/test-utils/http'
import { fakeAuth } from '@/utils/test-utils/services'

const planUrl = 'https://sandbox-api.polar.sh/v1/config/validate'
const organizationUrl = 'https://sandbox-api.polar.sh/v1/organizations/org-1'

const acme: ActiveOrganization = {
  id: 'org-1',
  name: 'Acme',
  slug: 'acme',
  environment: 'sandbox',
}

const source = [
  '{',
  '  "meters": [',
  '    {',
  '      "external_id": "tool-calls",',
  '      "filter": { "conjunction": "qwe", "clauses": [] }',
  '    }',
  '  ]',
  '}',
].join('\n')

let api: ReturnType<typeof fakeHttp>

const run = (file: string, options: CatalogOptions = {}) =>
  Effect.runPromise(
    Effect.gen(function* () {
      const clients = {
        sandbox: yield* authenticatedClient('sandbox'),
        production: yield* authenticatedClient('production'),
        local: yield* authenticatedClient('local'),
      }
      const config = yield* loader(yield* FileSystem.FileSystem)(file)
      return yield* plan(clients)(config, acme, options)
    }).pipe(
      Effect.provide(Layer.mergeAll(BunServices.layer, api.layer)),
      Effect.provideService(Auth, fakeAuth({ environment: 'sandbox' }).auth),
    ),
  )

let directory: string

beforeEach(async () => {
  api = fakeHttp()
  directory = await mkdtemp(join(tmpdir(), 'polar-config-'))
})

afterEach(async () => {
  await rm(directory, { recursive: true, force: true })
})

const write = async (content: string, name = 'polar.json') => {
  const file = join(directory, name)
  await writeFile(file, content)
  return file
}

const failure = (promise: Promise<unknown>) =>
  promise.then(
    () => {
      throw new Error('expected failure')
    },
    (error: unknown) =>
      error as { _tag: string; message: string; hint?: string },
  )

describe('plan', () => {
  test('returns the planned changes and the issues mapped onto the file', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [
        {
          resource: 'meter',
          external_id: 'tool-calls',
          action: 'created',
          diff: [{ field: 'name', before: null, after: 'Tool calls' }],
        },
        {
          resource: 'benefit',
          external_id: 'support',
          action: 'unchanged',
          diff: [],
        },
      ],
      issues: [
        {
          severity: 'warning',
          type: 'unknown_event',
          loc: ['body', 'meters', 0, 'filter', 'clauses', 0, 'value'],
          msg: 'No events with this name have been received yet.',
          input: 'tool_call',
        },
      ],
    })

    const result = await run(await write(source))

    expect(result.entries).toEqual([
      {
        section: 'meters',
        id: 'tool-calls',
        action: 'created',
        diff: [{ field: 'name', before: null, after: 'Tool calls' }],
      },
      { section: 'benefits', id: 'support', action: 'unchanged', diff: [] },
    ])
    expect(result.issues).toEqual([
      {
        severity: 'warning',
        code: 'unknown_event',
        path: 'meters.tool-calls.filter.clauses.0.value',
        message: 'No events with this name have been received yet.',
        got: '"tool_call"',
        location: { line: 5, column: 52, length: 2 },
      },
    ])
  })

  test('suggests the name a misspelled event or reference was meant to be', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [],
      issues: [
        {
          severity: 'warning',
          type: 'unknown_event',
          loc: ['body', 'meters', 0, 'filter', 'clauses', 0, 'value'],
          msg: 'No events with this name have been received yet.',
          input: 'tool_cal',
        },
        {
          severity: 'error',
          type: 'unknown_reference',
          loc: ['body', 'benefits', 0, 'meter_id'],
          msg: 'No meter in this config has this external_id.',
          input: 'tool-call',
        },
        {
          severity: 'error',
          type: 'unknown_reference',
          loc: ['body', 'products', 0, 'benefits', 0],
          msg: 'No benefit in this config has this external_id.',
          input: 'tool-call',
        },
      ],
    })
    const names = `GET https://sandbox-api.polar.sh/v1/events/names?organization_id=org-1&source=user&limit=100`
    api.routes[`${names}&page=1`] = Response.json({
      items: [{ name: 'storage' }],
      pagination: { max_page: 2 },
    })
    api.routes[`${names}&page=2`] = Response.json({
      items: [{ name: 'tool_call' }],
      pagination: { max_page: 2 },
    })

    const result = await run(await write(source))

    expect(result.issues.map(({ suggestion }) => suggestion)).toEqual([
      'tool_call',
      'tool-calls',
      undefined,
    ])
  })

  test('suggests the slug a misspelled custom field was meant to be', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [],
      issues: [
        {
          severity: 'error',
          type: 'unknown_reference',
          loc: ['body', 'products', 0, 'custom_fields', 0, 'field'],
          msg: 'No custom field in this config has this slug.',
          input: 'compnay',
        },
      ],
    })
    const config = JSON.stringify({
      custom_fields: [{ slug: 'company' }],
      products: [{ external_id: 'pro', custom_fields: [{ field: 'compnay' }] }],
    })

    const [issue] = (await run(await write(config))).issues

    expect(issue).toMatchObject({
      path: 'products.pro.custom_fields.0.field',
      suggestion: 'company',
    })
  })

  test('lists removals, in place of the deprecated entry', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [
        {
          resource: 'benefit',
          external_id: 'support',
          action: 'unchanged',
          diff: [],
        },
      ],
      removed: [
        { resource: 'benefit', external_id: 'support', reason: 'deprecated' },
        { resource: 'product', external_id: 'legacy', reason: 'missing' },
      ],
      issues: [],
    })

    const result = await run(await write(source))

    expect(result.entries).toEqual([
      {
        section: 'benefits',
        id: 'support',
        action: 'removed',
        reason: 'deprecated',
        diff: [],
      },
      {
        section: 'products',
        id: 'legacy',
        action: 'removed',
        reason: 'missing',
        diff: [],
      },
    ])
  })

  test('prices without a currency get the organization default', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [
        {
          resource: 'product',
          external_id: 'starter',
          action: 'created',
          diff: [
            {
              field: 'prices',
              before: null,
              after: [
                { amount_type: 'fixed', price_amount: 1000 },
                {
                  amount_type: 'metered_unit',
                  meter: 'api-calls',
                  unit_amount: '0.5',
                },
              ],
            },
          ],
        },
      ],
      issues: [],
    })
    api.routes[`GET ${organizationUrl}`] = Response.json({
      default_presentment_currency: 'eur',
    })

    const result = await run(await write(source))

    expect(result.entries[0]?.diff).toEqual([
      {
        field: 'prices',
        before: null,
        after: [
          { amount_type: 'fixed', price_amount: 1000, price_currency: 'eur' },
          {
            amount_type: 'metered_unit',
            meter: 'api-calls',
            unit_amount: '0.5',
            price_currency: 'eur',
          },
        ],
      },
    ])
  })

  test('skips the organization lookup when every price has a currency', async () => {
    const prices = [
      { amount_type: 'fixed', price_currency: 'usd', price_amount: 1000 },
    ]
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [
        {
          resource: 'product',
          external_id: 'starter',
          action: 'created',
          diff: [{ field: 'prices', before: null, after: prices }],
        },
      ],
      issues: [],
    })

    const result = await run(await write(source))

    expect(result.entries[0]?.diff).toEqual([
      { field: 'prices', before: null, after: prices },
    ])
    expect(api.urls()).toEqual([planUrl])
  })

  test('keeps the catalog the plan publishes', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [],
      catalog: { before: { id: 'catalog-1', name: 'v1' }, name: 'v2' },
      issues: [],
    })

    const result = await run(await write(source))

    expect(result.catalog).toEqual({ before: { name: 'v1' }, name: 'v2' })
  })

  test('turns 422 structural errors into issues with no changes', async () => {
    api.routes[`POST ${planUrl}`] = Response.json(
      {
        error: 'RequestValidationError',
        detail: [
          {
            type: 'missing',
            loc: ['body', 'meters', 0, 'name'],
            msg: 'Field required',
          },
        ],
      },
      { status: 422 },
    )

    const result = await run(await write(source))

    expect(result.entries).toEqual([])
    expect(result.issues.map((issue) => [issue.severity, issue.code])).toEqual([
      ['error', 'missing'],
    ])
  })

  test('explains when config is not enabled', async () => {
    api.routes[`POST ${planUrl}`] = Response.json(
      { error: 'ConfigAsCodeNotEnabled', detail: 'nope' },
      { status: 403 },
    )

    const error = await failure(run(await write(source)))

    expect(error.message).toBe('Config is not enabled for Acme')
  })

  test('explains a missing route instead of blaming the organization', async () => {
    api.routes[`POST ${planUrl}`] = new Response('Not Found', { status: 404 })

    const error = await failure(run(await write(source)))

    expect(error.message).toBe(
      'Config commands are not available in sandbox yet',
    )
  })

  test('asks for the read scope on other 403s', async () => {
    api.routes[`POST ${planUrl}`] = Response.json(
      { error: 'NotPermitted', detail: 'Not permitted' },
      { status: 403 },
    )

    const error = await failure(
      run(await write(JSON.stringify({ meters: [], benefits: [] }))),
    )

    expect(error.hint).toBe(
      'The token needs the meters:read, benefits:read scopes.',
    )
  })

  test('lists settings changes first, grouped by section', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [],
      settings: {
        action: 'updated',
        diff: [
          { field: 'payments.currency', before: 'usd', after: 'eur' },
          { field: 'payments.tax', before: 'location', after: 'inclusive' },
        ],
      },
      issues: [],
    })

    const result = await run(
      await write(
        JSON.stringify({
          settings: { payments: { currency: 'eur' } },
          meters: [],
        }),
      ),
    )

    expect(result.entries).toEqual([
      {
        section: 'settings',
        id: 'payments',
        action: 'updated',
        diff: [
          { field: 'currency', before: 'usd', after: 'eur' },
          { field: 'tax', before: 'location', after: 'inclusive' },
        ],
      },
    ])
  })

  test('asks for the organizations scope for settings', async () => {
    api.routes[`POST ${planUrl}`] = Response.json(
      { error: 'NotPermitted', detail: 'Not permitted' },
      { status: 403 },
    )

    const error = await failure(
      run(await write(JSON.stringify({ settings: {}, meters: [] }))),
    )

    expect(error.hint).toBe(
      'The token needs the meters:read, organizations:read scopes.',
    )
  })
})

describe('plan against the live catalog', () => {
  const catalog = JSON.stringify(
    {
      meters: [{ external_id: 'tool-calls', name: 'Tool calls' }],
      custom_fields: [{ slug: 'company', name: 'Company' }],
      benefits: [
        {
          external_id: 'support',
          description: 'Support',
          properties: { meter: 'tool-calls', units: 10 },
        },
      ],
      products: [
        { external_id: 'starter', name: 'Starter' },
        {
          external_id: 'pro',
          name: 'Pro',
          prices: [
            { amount_type: 'fixed', price_currency: 'usd', price_amount: 2500 },
          ],
        },
        { external_id: 'team', name: 'Team' },
      ],
    },
    null,
    2,
  )

  const lookupUrl = (section: string, externalId: string) =>
    `https://sandbox-api.polar.sh/v1/${section}/?organization_id=org-1&catalog_status=live&limit=100&external_id=${externalId}`

  const prices = (amount: number) => [
    { amount_type: 'fixed', price_currency: 'usd', price_amount: amount },
  ]

  const planned = {
    changes: [
      {
        resource: 'meter',
        external_id: 'tool-calls',
        action: 'updated',
        diff: [{ field: 'name', before: 'Tool', after: 'Tool calls' }],
      },
      {
        resource: 'custom_field',
        external_id: 'company',
        action: 'updated',
        diff: [{ field: 'name', before: 'Firm', after: 'Company' }],
      },
      {
        resource: 'benefit',
        external_id: 'support',
        action: 'updated',
        diff: [
          {
            field: 'properties',
            before: { meter: 'tool-calls', units: 10 },
            after: { meter: 'tool-calls', units: 10 },
          },
        ],
      },
      { resource: 'product', external_id: 'starter', action: 'created' },
      {
        resource: 'product',
        external_id: 'pro',
        action: 'updated',
        diff: [
          { field: 'prices', before: prices(2000), after: prices(2500) },
          { field: 'name', before: 'Pro plan', after: 'Pro' },
        ],
      },
      { resource: 'product', external_id: 'team', action: 'unchanged' },
    ],
    issues: [],
  }

  beforeEach(() => {
    api.routes[`POST ${planUrl}`] = Response.json(planned)
  })

  const liveIds = (ids: Record<string, string>) => {
    for (const [key, id] of Object.entries(ids)) {
      const [section = '', externalId = ''] = key.split('.')
      api.routes[`GET ${lookupUrl(section, externalId)}`] = Response.json({
        items: [{ id, external_id: externalId }],
      })
    }
  }

  test('warns that publishing gives each changed product, benefit and meter a new ID', async () => {
    liveIds({
      'meters.tool-calls': 'b4e3c1f2-0d0e-4a52-9a4f-6f3c2c1d0e01',
      'benefits.support': 'b4e3c1f2-0d0e-4a52-9a4f-6f3c2c1d0e02',
      'products.pro': 'b4e3c1f2-0d0e-4a52-9a4f-6f3c2c1d0e03',
    })

    const { issues } = await run(await write(catalog))

    expect(issues).toEqual([
      {
        severity: 'warning',
        code: 'new_version_id',
        path: 'meters.tool-calls',
        message:
          'Publishing gives meters.tool-calls a new ID. Code that reads usage with its current ID reads the old meter. Use the external ID "tool-calls" instead of b4e3c1f2-0d0e-4a52-9a4f-6f3c2c1d0e01.',
        got: undefined,
        cause: 'name changed',
        location: { line: 5, column: 15, length: 12 },
      },
      {
        severity: 'warning',
        code: 'new_version_id',
        path: 'benefits.support',
        message:
          'Publishing gives benefits.support a new ID. Customers who already have it keep the current ID and new customers get the new one, so code that checks for the current ID misses them. Use the external ID "support" instead of b4e3c1f2-0d0e-4a52-9a4f-6f3c2c1d0e02.',
        got: undefined,
        cause: 'uses meter tool-calls, which changed',
        location: { line: 19, column: 18, length: 12 },
      },
      {
        severity: 'warning',
        code: 'new_version_id',
        path: 'products.pro',
        message:
          'Publishing gives products.pro a new ID. Code that stores its current ID stops working: a checkout with it fails with "Product is no longer sold". Use the external ID "pro" instead of b4e3c1f2-0d0e-4a52-9a4f-6f3c2c1d0e03.',
        got: undefined,
        cause: 'price and 1 more field changed',
        location: { line: 36, column: 27, length: 4 },
      },
    ])
  })

  test('falls back to the external ID when the change is not in the file', async () => {
    api.routes[`POST ${planUrl}`] = Response.json({
      changes: [
        {
          resource: 'product',
          external_id: 'pro',
          action: 'updated',
          diff: [{ field: 'visibility', before: 'private', after: 'public' }],
        },
      ],
      issues: [],
    })
    liveIds({ 'products.pro': 'p-1' })

    const [issue] = (await run(await write(catalog))).issues

    expect(issue).toMatchObject({
      cause: 'a field changed',
      location: { line: 30, column: 22, length: 5 },
    })
  })

  test('looks up the current IDs with the API version that filters by external ID', async () => {
    liveIds({
      'meters.tool-calls': 'm-1',
      'benefits.support': 'b-1',
      'products.pro': 'p-1',
    })

    await run(await write(catalog))

    const lookups = api.requests.filter(({ method }) => method === 'GET')
    expect(lookups.map(({ url }) => url).toSorted()).toEqual(
      [
        lookupUrl('benefits', 'support'),
        lookupUrl('meters', 'tool-calls'),
        lookupUrl('products', 'pro'),
      ].toSorted(),
    )
    expect(
      lookups.map((request) => request.headers.get('Polar-Version')),
    ).toEqual(['2027-01', '2027-01', '2027-01'])
  })

  test('ignores rows for other external IDs', async () => {
    liveIds({ 'meters.tool-calls': 'm-1', 'benefits.support': 'b-1' })
    api.routes[`GET ${lookupUrl('products', 'pro')}`] = Response.json({
      items: [{ id: 'p-other', external_id: 'starter' }],
    })

    const { issues } = await run(await write(catalog))

    expect(issues.find(({ path }) => path === 'products.pro')?.message).toBe(
      'Publishing gives products.pro a new ID. Code that stores its current ID stops working: a checkout with it fails with "Product is no longer sold". Use the external ID "pro" instead.',
    )
  })

  test('leaves the current ID out when the lookup fails', async () => {
    api.routes[`GET ${lookupUrl('meters', 'tool-calls')}`] = new Response(
      null,
      { status: 500 },
    )
    liveIds({ 'benefits.support': 'b-1', 'products.pro': 'p-1' })

    const { issues } = await run(await write(catalog))

    expect(issues.map(({ message }) => message)).toEqual([
      'Publishing gives meters.tool-calls a new ID. Code that reads usage with its current ID reads the old meter. Use the external ID "tool-calls" instead.',
      expect.stringContaining('instead of b-1.'),
      expect.stringContaining('instead of p-1.'),
    ])
  })

  test('does not warn when planning against a draft', async () => {
    api.routes[`POST ${planUrl}?catalog_id=cat-draft`] = Response.json(planned)

    const { issues } = await run(await write(catalog), {
      catalogId: 'cat-draft',
    })

    expect(issues).toEqual([])
    expect(api.urls()).toEqual([`${planUrl}?catalog_id=cat-draft`])
  })
})
