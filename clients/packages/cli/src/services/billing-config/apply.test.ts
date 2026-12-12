import { afterEach, beforeEach, describe, expect, test } from 'vitest'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { BunServices } from '@effect/platform-bun'
import { Effect, FileSystem, Layer } from 'effect'
import type { ActiveOrganization } from '@/schemas/Auth'
import type { BillingConfigError } from '@/schemas/BillingConfig'
import { CONFIG_SCHEMA_URL } from '@/services/api'
import { Auth } from '@/services/auth'
import { apply } from '@/services/billing-config/apply'
import { loader } from '@/services/billing-config/load'
import { authenticatedClient } from '@/services/client'
import { fakeHttp } from '@/utils/test-utils/http'
import { fakeAuth } from '@/utils/test-utils/services'

const applyUrl = 'https://sandbox-api.polar.sh/v1/config/draft'

const schema = (version: string) =>
  `${CONFIG_SCHEMA_URL.split('?')[0]}?version=${encodeURIComponent(version)}`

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

const run = (file: string, name?: string) =>
  Effect.runPromise(
    Effect.gen(function* () {
      const clients = {
        sandbox: yield* authenticatedClient('sandbox'),
        production: yield* authenticatedClient('production'),
        local: yield* authenticatedClient('local'),
      }
      const config = yield* loader(yield* FileSystem.FileSystem)(file)
      return yield* apply(clients)(config, acme, { name })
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
    (error: unknown) => error as BillingConfigError,
  )

describe('apply', () => {
  test('posts the config for the organization and reports what happened', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json({
      changes: [
        { resource: 'meter', external_id: 'tool-calls', action: 'created' },
        { resource: 'product', external_id: 'pro', action: 'updated' },
      ],
    })

    const result = await run(await write(source))

    const [request] = api.requests
    expect(request?.headers.get('Polar-Organization')).toBe('org-1')
    expect(await request?.json()).toEqual(JSON.parse(source))
    expect(result).toEqual({
      status: 'applied',
      entries: [
        { section: 'meters', id: 'tool-calls', action: 'created', diff: [] },
        { section: 'products', id: 'pro', action: 'updated', diff: [] },
      ],
    })
  })

  test('saves product and benefit changes to the draft catalog', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json({
      changes: [{ resource: 'product', external_id: 'pro', action: 'created' }],
      catalog: {
        before: { id: 'cat-live', name: 'v3' },
        after: { id: 'cat-draft', name: null },
      },
    })

    const result = await run(await write(source))

    expect(result).toEqual({
      status: 'applied',
      entries: [
        { section: 'products', id: 'pro', action: 'created', diff: [] },
      ],
      draft: { id: 'cat-draft', name: null },
    })
  })

  test('sends the catalog name alongside the config', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json({ changes: [] })

    await run(await write(source), 'Spring launch')

    expect(await api.requests[0]?.json()).toEqual({
      ...JSON.parse(source),
      catalog_name: 'Spring launch',
    })
  })

  test('keeps a catalog name from the file when no name is given', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json({ changes: [] })
    const named = { ...JSON.parse(source), catalog_name: 'From file' }

    await run(await write(JSON.stringify(named)))

    expect(await api.requests[0]?.json()).toEqual(named)
  })

  test('leaves the $schema line out of the request', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json({ changes: [] })
    const config = JSON.parse(source)

    await run(
      await write(
        JSON.stringify({ $schema: 'https://example.com', ...config }),
      ),
    )

    expect(await api.requests[0]?.json()).toEqual(config)
  })

  test('sends the version in $schema as the Polar-Version header', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json({ changes: [] })
    const config = JSON.parse(source)

    await run(
      await write(JSON.stringify({ $schema: schema('2027-01'), ...config })),
    )

    expect(api.requests[0]?.headers.get('Polar-Version')).toBe('2027-01')
    expect(await api.requests[0]?.json()).toEqual(config)
  })

  test.each([
    ['no $schema', {}],
    ['a $schema without a version', { $schema: schema('').split('?')[0] }],
    [
      'a $schema that is not the config one',
      { $schema: 'https://example.com/schema.json?version=3' },
    ],
  ])('sends no Polar-Version header for a file with %s', async (_, keys) => {
    api.routes[`POST ${applyUrl}`] = Response.json({ changes: [] })

    await run(await write(JSON.stringify({ ...keys, ...JSON.parse(source) })))

    expect(api.requests[0]?.headers.has('Polar-Version')).toBe(false)
  })

  test('explains an API version Polar does not support', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      { detail: 'Not Found' },
      { status: 404 },
    )
    const file = await write(JSON.stringify({ $schema: schema('2020-01') }))

    const error = await failure(run(file))

    expect(error.message).toBe(
      `${file} asks for API version 2020-01, which Polar does not support`,
    )
    expect(error.hint).toBe(`Set "$schema" to "${CONFIG_SCHEMA_URL}".`)
  })

  test('rejects a malformed API version without calling the API', async () => {
    const error = await failure(
      run(
        await write(JSON.stringify({ $schema: schema('2027\u0007-01\rdone') })),
      ),
    )

    expect(error.message).toContain('asks for API version 2027-01done,')
    expect(api.requests).toEqual([])
  })

  test('keeps the message of a 404 that is not about the API version', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      { error: 'CatalogNotFound', detail: 'Not found' },
      { status: 404, headers: { 'Polar-Version': '2027-01' } },
    )

    const error = await failure(
      run(await write(JSON.stringify({ $schema: schema('2027-01') }))),
    )

    expect(error.message).toBe(
      'Config commands are not available in sandbox yet',
    )
  })

  test('maps 422 validation errors onto the file', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      {
        error: 'RequestValidationError',
        detail: [
          {
            type: 'enum',
            loc: ['body', 'meters', 0, 'filter', 'conjunction'],
            msg: "Input should be 'and' or 'or'",
            input: 'qwe',
          },
          {
            type: 'missing',
            loc: ['body', 'meters', 0, 'name'],
            msg: 'Field required',
            input: {
              external_id: 'tool-calls',
              filter: { conjunction: 'qwe', clauses: [] },
            },
          },
        ],
      },
      { status: 422 },
    )

    const result = await run(await write(source))

    expect(result).toEqual({
      status: 'rejected',
      issues: [
        {
          severity: 'error',
          code: 'enum',
          path: 'meters.tool-calls.filter.conjunction',
          message: "Input should be 'and' or 'or'",
          got: '"qwe"',
          location: { line: 5, column: 34, length: 5 },
        },
        {
          severity: 'error',
          code: 'missing',
          path: 'meters.tool-calls.name',
          message: 'Field required',
          got: undefined,
          location: { line: 3, column: 5, length: 1 },
        },
      ],
    })
  })

  test('maps a ConfigInvalid rejection with mixed severities onto the file', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      {
        error: 'ConfigInvalid',
        detail: [
          {
            severity: 'error',
            type: 'duplicate_external_id',
            loc: ['body', 'meters', 0, 'external_id'],
            msg: 'Duplicate external_id.',
            input: 'tool-calls',
          },
          {
            severity: 'warning',
            type: 'unknown_event',
            loc: ['body', 'meters', 0, 'filter', 'clauses', 0, 'value'],
            msg: 'No events with this name have been received yet.',
            input: 'tool_call',
          },
        ],
      },
      { status: 409 },
    )

    const result = await run(await write(source))

    expect(result.status).toBe('rejected')
    if (result.status !== 'rejected') return
    expect(
      result.issues.map((issue) => [issue.severity, issue.code, issue.path]),
    ).toEqual([
      ['error', 'duplicate_external_id', 'meters.tool-calls.external_id'],
      ['warning', 'unknown_event', 'meters.tool-calls.filter.clauses.0.value'],
    ])
  })

  test('asks to retry on a concurrent change', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      { error: 'ConfigMeterConflict', detail: 'Retry.' },
      { status: 409 },
    )

    const error = await failure(run(await write(source)))

    expect(error.message).toContain('at the same time')
    expect(error.hint).toContain('again')
  })

  test('explains when config is not enabled for the organization', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      { error: 'ConfigAsCodeNotEnabled', detail: 'Config is not enabled.' },
      { status: 403 },
    )

    const error = await failure(run(await write(source)))

    expect(error.message).toBe('Config is not enabled for Acme')
    expect(error.hint).toBe(
      'Run polar config init --org org-1 to turn it on. If the organization already has a catalog, move your config file aside and run init again to import it.',
    )
  })

  test('relays why the API refuses the change', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      {
        error: 'NotPermitted',
        detail: "You don't have permission to manage custom fields",
      },
      { status: 403 },
    )

    const error = await failure(
      run(await write(JSON.stringify({ meters: [], custom_fields: [] }))),
    )

    expect(error.message).toBe(
      "You don't have permission to manage custom fields",
    )
    expect(error.hint).toBeUndefined()
  })

  test('names the scope the API says is missing', async () => {
    api.routes[`POST ${applyUrl}`] = Response.json(
      {
        error: 'insufficient_scope',
        error_description:
          'The request requires higher privileges than provided by the access token. Any of these scopes grants access: custom_fields:write.',
      },
      {
        status: 403,
        headers: {
          'WWW-Authenticate':
            'Bearer realm="polar", scope="custom_fields:write", error="insufficient_scope", error_description="The request requires higher privileges than provided by the access token. Any of these scopes grants access: custom_fields:write."',
        },
      },
    )

    const error = await failure(
      run(await write(JSON.stringify({ meters: [], custom_fields: [] }))),
    )

    expect(error.message).toBe(
      'The request requires higher privileges than provided by the access token. Any of these scopes grants access: custom_fields:write.',
    )
    expect(error.hint).toBe('The token needs the custom_fields:write scope.')
  })

  test('falls back to a generic message when the 403 says nothing', async () => {
    api.routes[`POST ${applyUrl}`] = new Response(null, { status: 403 })

    const error = await failure(run(await write(source)))

    expect(error.message).toBe('You do not have access to Acme')
    expect(error.hint).toBeUndefined()
  })

  test('reports other API failures', async () => {
    api.routes[`POST ${applyUrl}`] = new Response(null, { status: 500 })

    const error = await failure(run(await write(source)))

    expect(error._tag).toBe('BillingConfigError')
  })
})
