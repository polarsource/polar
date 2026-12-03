import { afterEach, beforeEach, describe, expect, test } from 'vitest'
import {
  mkdir,
  mkdtemp,
  readFile,
  realpath,
  rm,
  writeFile,
} from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { BunServices } from '@effect/platform-bun'
import { Effect, FileSystem, Layer } from 'effect'
import type { ActiveOrganization } from '@/schemas/Auth'
import { CONFIG_SCHEMA_URL } from '@/services/api'
import { Auth } from '@/services/auth'
import {
  init,
  type InitTarget,
  type NameResources,
} from '@/services/billing-config/init'
import { authenticatedClient } from '@/services/client'
import { fakeHttp } from '@/utils/test-utils/http'
import { fakeAuth } from '@/utils/test-utils/services'

const exportUrl = 'https://sandbox-api.polar.sh/v1/config/'
const initUrl = 'https://sandbox-api.polar.sh/v1/config/init'
const draftUrl = 'https://sandbox-api.polar.sh/v1/config/draft'

const acme: ActiveOrganization = {
  id: 'org-1',
  name: 'Acme',
  slug: 'acme',
  environment: 'sandbox',
}

const EMPTY = { meters: [], benefits: [], products: [] }
const PRO = '{"products":[{"external_id":"pro","name":"Pro"}]}'

const exported = (
  config: object = EMPTY,
  skipped: object[] = [],
  enabled = false,
) => Response.json({ enabled, config, skipped, catalog: null })

const acceptSuggestions: NameResources<never, never> = (resources) =>
  Effect.succeed(
    resources.map(({ resource, id, name, suggestion }) => ({
      resource,
      id,
      name,
      external_id: suggestion,
    })),
  )

let api: ReturnType<typeof fakeHttp>
let directory: string
let cwd: string

beforeEach(async () => {
  let enabled = false
  api = fakeHttp({
    [`GET ${exportUrl}`]: () => exported(EMPTY, [], enabled),
    [`POST ${initUrl}`]: () => {
      enabled = true
      return new Response(null, { status: 204 })
    },
    [`POST ${draftUrl}`]: () =>
      Response.json({
        changes: [
          { resource: 'product', external_id: 'pro', action: 'created' },
        ],
      }),
  })
  directory = await realpath(await mkdtemp(join(tmpdir(), 'polar-init-')))
  cwd = process.cwd()
  process.chdir(directory)
})

afterEach(async () => {
  process.chdir(cwd)
  await rm(directory, { recursive: true, force: true })
})

const run = (
  target: Partial<InitTarget> = {},
  name: NameResources<never, never> = acceptSuggestions,
) =>
  Effect.runPromise(
    Effect.gen(function* () {
      const clients = {
        sandbox: yield* authenticatedClient('sandbox'),
        production: yield* authenticatedClient('production'),
        local: yield* authenticatedClient('local'),
      }
      const fs = yield* FileSystem.FileSystem
      return yield* init(fs, clients)(
        acme,
        {
          directory,
          file: undefined,
          format: undefined,
          org: undefined,
          ...target,
        },
        name,
      )
    }).pipe(
      Effect.provide(Layer.mergeAll(BunServices.layer, api.layer)),
      Effect.provideService(Auth, fakeAuth({ environment: 'sandbox' }).auth),
    ),
  )

const failure = (promise: Promise<unknown>) =>
  promise.then(
    () => {
      throw new Error('expected failure')
    },
    (error: unknown) => error as { message: string; hint?: string },
  )

const read = (file: string) => readFile(join(directory, file), 'utf8')

const project = (manifest = '{}') =>
  writeFile(join(directory, 'package.json'), manifest)

describe('init', () => {
  test('writes an empty TypeScript config and names the package to install', async () => {
    await project()

    const result = await run()

    expect(result).toEqual({
      status: 'written',
      file: 'polar.config.ts',
      format: 'ts',
      imported: { meters: 0, benefits: 0, products: 0 },
      keyed: [],
      skipped: [],
      install: ['npm', 'install', '@polar-sh/config'],
      installDirectory: directory,
      already_enabled: false,
      types: 'polar-env.d.ts',
    })
    expect(await read('polar.config.ts')).toContain(
      "import { defineConfig } from '@polar-sh/config'",
    )
    expect(await read('polar-env.d.ts')).toContain(
      'resources: ResourcesOf<typeof import("./polar.config.js").default>;',
    )
    expect(api.requests[0]!.headers.get('Polar-Organization')).toBe('org-1')
  })

  test('enables config for the organization before writing the file', async () => {
    await run()

    const enable = api.requests.find((request) => request.url === initUrl)!
    expect(enable.method).toBe('POST')
    expect(enable.headers.get('Polar-Organization')).toBe('org-1')
  })

  test('does not enable an organization that already manages its catalog as code', async () => {
    api.routes[`GET ${exportUrl}`] = exported(EMPTY, [], true)

    const result = await run()

    expect(result.already_enabled).toBe(true)
    expect(api.urls()).not.toContain(initUrl)
    expect(await read('polar.config.json')).toBeDefined()
  })

  test('writes nothing when config cannot be enabled', async () => {
    api.routes[`POST ${initUrl}`] = Response.json(
      { error: 'NotPermitted' },
      { status: 403 },
    )

    const error = await failure(run())

    expect(error.message).toBe('You do not have access to Acme')
    expect(error.hint).toBe('The token needs the organizations:write scope.')
    await expect(read('polar.config.json')).rejects.toThrow()
  })

  test.each([
    [
      'ConfigUnsupportedResources',
      'Config can only manage feature flag and meter credit benefits, and products with fixed, metered, seat-based or unit-based prices. Unsupported: benefit Priority support, product Tip jar.',
    ],
    [
      'ConfigTooManyResources',
      'This organization has 130 products. A config holds at most 100 products. Remove or archive the ones you no longer use, then try again.',
    ],
  ])('writes nothing when the server refuses with %s', async (name, detail) => {
    api.routes[`GET ${exportUrl}`] = Response.json(
      { error: name, detail },
      { status: 409 },
    )

    const error = await failure(run())

    expect(error.message).toBe('Config cannot manage everything in Acme yet')
    expect(error.hint).toBe(detail)
    expect(api.urls()).not.toContain(initUrl)
    await expect(read('polar.config.json')).rejects.toThrow()
  })

  test('writes into the project directory and shows the path from the current one', async () => {
    await project()
    await mkdir(join(directory, 'src'))
    process.chdir(join(directory, 'src'))

    const result = await run()

    expect(result.file).toBe('../polar.config.ts')
    expect(result.types).toBe('../polar-env.d.ts')
    expect(await read('polar.config.ts')).toContain('defineConfig')
  })

  test('leaves a polar-env.d.ts it did not write alone', async () => {
    await project()
    await writeFile(join(directory, 'polar-env.d.ts'), 'export {}\n')

    const result = await run()

    expect(result.types).toBeUndefined()
    expect(await read('polar-env.d.ts')).toBe('export {}\n')
  })

  test('writes polar-env.d.ts next to a TypeScript config it keeps', async () => {
    await writeFile(
      join(directory, 'polar.config.ts'),
      'export default { products: [{ external_id: "pro", name: "Pro" }] }\n',
    )

    const result = await run()

    expect(result).toMatchObject({ status: 'kept', types: 'polar-env.d.ts' })
    expect(await read('polar-env.d.ts')).toContain(
      'import("./polar.config.js")',
    )
  })

  test('writes an empty JSON config with nothing to install without a package.json', async () => {
    const result = await run()

    expect(result).toEqual({
      status: 'written',
      file: 'polar.config.json',
      format: 'json',
      imported: { meters: 0, benefits: 0, products: 0 },
      keyed: [],
      skipped: [],
      install: undefined,
      installDirectory: undefined,
      already_enabled: false,
    })
    expect(JSON.parse(await read('polar.config.json'))).toEqual({
      $schema: CONFIG_SCHEMA_URL,
      meters: [],
      benefits: [],
      products: [],
    })
  })

  test('leaves settings at their default out of the config', async () => {
    const settings = (tax: string, pausing: boolean) => ({
      payments: { currency: 'usd', tax },
      customer_portal: { allow_pausing: pausing },
    })
    api.routes[`GET ${exportUrl}`] = () =>
      Response.json({
        enabled: false,
        config: { settings: settings('inclusive', false), ...EMPTY },
        default_settings: settings('location', false),
        skipped: [],
        catalog: null,
      })

    await run()

    expect(JSON.parse(await read('polar.config.json'))).toEqual({
      $schema: CONFIG_SCHEMA_URL,
      settings: { payments: { tax: 'inclusive' } },
      ...EMPTY,
    })
  })

  test('writes empty settings when all are at their default', async () => {
    const settings = { payments: { currency: 'usd', tax: 'location' } }
    api.routes[`GET ${exportUrl}`] = () =>
      Response.json({
        enabled: false,
        config: { settings, ...EMPTY },
        default_settings: settings,
        skipped: [],
        catalog: null,
      })

    await run()

    expect(JSON.parse(await read('polar.config.json'))).toEqual({
      $schema: CONFIG_SCHEMA_URL,
      settings: {},
      ...EMPTY,
    })
  })

  test('picks the package manager from the lockfile, then from package.json', async () => {
    await project('{"packageManager":"yarn@4.0.0"}')
    expect((await run({ file: 'a.ts' })).install).toEqual([
      'yarn',
      'add',
      '@polar-sh/config',
    ])

    await writeFile(join(directory, 'pnpm-lock.yaml'), '')
    expect((await run({ file: 'b.ts' })).install).toEqual([
      'pnpm',
      'add',
      '@polar-sh/config',
    ])
  })

  test('has nothing to install once package.json declares the package, or without a package.json', async () => {
    expect((await run({ file: 'a.ts' })).install).toBeUndefined()

    await project('{"devDependencies":{"@polar-sh/config":"^1.0.0"}}')
    expect((await run({ file: 'b.ts' })).install).toBeUndefined()
  })

  test('installs when the package is only left over in node_modules', async () => {
    await project()
    await mkdir(join(directory, 'node_modules/@polar-sh/config'), {
      recursive: true,
    })
    await writeFile(
      join(directory, 'node_modules/@polar-sh/config/package.json'),
      '{}',
    )

    expect((await run()).install).toEqual([
      'npm',
      'install',
      '@polar-sh/config',
    ])
  })

  test('installs into the project root for a path given from a subdirectory', async () => {
    await project()
    await mkdir(join(directory, 'src'))
    process.chdir(join(directory, 'src'))

    const result = await run({ directory: process.cwd(), file: 'a.ts' })

    expect(result.install).toEqual(['npm', 'install', '@polar-sh/config'])
    expect(result.installDirectory).toBe(directory)
  })

  test('reads the workspace package manager from a workspace package', async () => {
    await project('{"packageManager":"pnpm@10.0.0"}')
    const workspacePackage = join(directory, 'packages/app')
    await mkdir(workspacePackage, { recursive: true })
    await writeFile(join(workspacePackage, 'package.json'), '{}')

    const result = await run({ directory: workspacePackage })

    expect(result.install).toEqual(['pnpm', 'add', '@polar-sh/config'])
    expect(result.installDirectory).toBe(workspacePackage)
  })

  test('uses --format for the default file name', async () => {
    expect((await run({ format: 'json' })).file).toBe('polar.config.json')
  })

  test('keeps an existing config file, enables config and saves the file as the draft', async () => {
    await writeFile(join(directory, 'polar.json'), PRO)

    const result = await run()

    expect(result).toMatchObject({
      status: 'kept',
      file: 'polar.json',
      format: 'json',
      already_enabled: false,
      drafted: [{ section: 'products', id: 'pro', action: 'created' }],
    })
    expect(await read('polar.json')).toBe(PRO)
    expect(api.urls()).toEqual([exportUrl, initUrl, draftUrl])
    expect(await api.requests.at(-1)?.json()).toEqual(JSON.parse(PRO))
  })

  test('refuses an existing config file when config is already on', async () => {
    await writeFile(join(directory, 'billing.json'), PRO)
    api.routes[`GET ${exportUrl}`] = () => exported(EMPTY, [], true)

    const error = await failure(run({ file: 'billing.json' }))

    expect(error.message).toBe(
      'billing.json already exists and config is already on for Acme',
    )
    expect(error.hint).toBe(
      'Run polar config draft billing.json to save billing.json to the draft.',
    )
    expect(api.urls()).toEqual([exportUrl])
  })

  test('does not enable config when the kept file cannot be read', async () => {
    await writeFile(join(directory, 'polar.json'), '{ broken')

    await failure(run())

    expect(api.urls()).toEqual([exportUrl])
  })

  test('does not enable config when the kept file asks for a malformed API version', async () => {
    await writeFile(
      join(directory, 'polar.json'),
      JSON.stringify({
        $schema: `${CONFIG_SCHEMA_URL.split('?')[0]}?version=latest`,
      }),
    )

    await failure(run())

    expect(api.urls()).toEqual([exportUrl])
  })

  test('says config is on when the draft rejects the kept file', async () => {
    await writeFile(join(directory, 'polar.json'), PRO)
    api.routes[`POST ${draftUrl}`] = () =>
      Response.json(
        { detail: [{ loc: ['body', 'products', 0], msg: 'bad', type: 'x' }] },
        { status: 422 },
      )

    const error = await failure(run())

    expect(error.message).toBe(
      'Config is on for Acme, but polar.json was not saved to the draft',
    )
    expect(error.hint).toBe(
      'Run polar config validate to see what to fix, then polar config draft.',
    )
    expect(api.urls()).toEqual([exportUrl, initUrl, draftUrl])
  })

  test('names the file and organization in the commands it suggests', async () => {
    await writeFile(join(directory, 'billing.json'), PRO)
    api.routes[`POST ${draftUrl}`] = () =>
      Response.json(
        { detail: [{ loc: ['body', 'products', 0], msg: 'bad', type: 'x' }] },
        { status: 422 },
      )

    const error = await failure(run({ file: 'billing.json', org: 'org-1' }))

    expect(error.hint).toBe(
      'Run polar config validate billing.json --org org-1 to see what to fix, then polar config draft billing.json --org org-1.',
    )
  })

  test('refuses an existing config file when the organization already has a catalog', async () => {
    await writeFile(join(directory, 'polar.json'), '{}')
    api.routes[`GET ${exportUrl}`] = () =>
      exported({ ...EMPTY, products: [{}, {}], meters: [{}] })

    const error = await failure(run())

    expect(error.message).toBe(
      'polar.json already exists and Acme already has 2 products, 1 meter',
    )
    expect(error.hint).toBe(
      "Move your config file aside and run polar config init --org org-1 to import Acme's catalog into a new file, then bring your changes over.",
    )
    expect(await read('polar.json')).toBe('{}')
    expect(api.urls()).toEqual([exportUrl])
  })

  test('counts resources without an external ID as part of the catalog', async () => {
    await writeFile(join(directory, 'polar.json'), '{}')
    api.routes[`GET ${exportUrl}`] = () =>
      exported(EMPTY, [
        {
          resource: 'product',
          id: 'p1',
          name: 'Legacy',
          reason: 'missing_external_id',
        },
        {
          resource: 'meter',
          id: 'm1',
          name: 'Old',
          reason: 'missing_external_id',
        },
        { resource: 'product', id: 'p2', name: 'Gone', reason: 'archived' },
      ])

    const error = await failure(run())

    expect(error.message).toBe(
      'polar.json already exists and Acme already has 1 product, 1 meter',
    )
    expect(api.urls()).toEqual([exportUrl])
  })

  test('points to validate when the organization with a catalog already uses config', async () => {
    await writeFile(join(directory, 'polar.json'), '{}')
    api.routes[`GET ${exportUrl}`] = () =>
      exported({ ...EMPTY, benefits: [{}] }, [], true)

    const error = await failure(run())

    expect(error.hint).toBe(
      'Run polar config validate to compare polar.json with Acme.',
    )
  })

  test('suggests updating or JSON when the catalog cannot be written as TypeScript', async () => {
    await project()
    api.routes[`GET ${exportUrl}`] = () =>
      exported({ ...EMPTY, settings: { unknown: {} } })

    const error = await failure(run())

    expect(error.message).toBe(
      "This version of the CLI can't write your catalog as TypeScript",
    )
    expect(error.hint).toBe(
      'Run polar update and try again, or pass --format json to create a JSON config instead. Not supported yet: settings.unknown',
    )
  })

  test('refuses file types it cannot write and a mismatched --format', async () => {
    expect((await failure(run({ file: 'polar.config.mjs' }))).message).toBe(
      'polar.config.mjs is not a file init can write',
    )
    expect(
      (await failure(run({ file: 'polar.json', format: 'ts' }))).message,
    ).toBe('polar.json is a .json file, but --format is ts')
  })

  test('names the scopes when the token cannot export the config', async () => {
    api.routes[`GET ${exportUrl}`] = Response.json(
      { error: 'NotPermitted' },
      { status: 403 },
    )

    const error = await failure(run())

    expect(error.message).toBe('You do not have access to Acme')
    expect(error.hint).toBe(
      'The token needs the organizations:read, meters:read, benefits:read, products:read scopes.',
    )
  })

  describe('an organization with a catalog', () => {
    const pro = {
      external_id: 'pro',
      name: 'Pro',
      description: null,
      recurring_interval: 'month',
      recurring_interval_count: 1,
      prices: [
        { amount_type: 'fixed', price_amount: 1000, price_currency: 'usd' },
      ],
      benefits: [],
      deprecated: null,
    }
    const unkeyed = [
      {
        resource: 'product',
        id: 'p-1',
        name: 'Pro',
        reason: 'missing_external_id',
      },
      {
        resource: 'product',
        id: 'p-2',
        name: 'Café Plan!',
        reason: 'missing_external_id',
      },
      { resource: 'meter', id: 'm-1', name: 'Old', reason: 'archived' },
      { resource: 'product', id: 'p-3', name: 'Tiers', reason: 'invalid' },
    ]

    beforeEach(() => {
      let exports = 0
      api.routes[`GET ${exportUrl}`] = () =>
        exports++ === 0
          ? exported({ ...EMPTY, products: [pro] }, unkeyed)
          : exported(
              {
                ...EMPTY,
                products: [
                  pro,
                  { ...pro, external_id: 'pro_2' },
                  { ...pro, external_id: 'cafe_plan' },
                ],
              },
              unkeyed.slice(2),
              true,
            )
    })

    test('names resources without an external ID, saves them and writes the full config', async () => {
      const offered: unknown[] = []

      const result = await run({ format: 'json' }, (resources, catalog) => {
        offered.push(...resources)
        return acceptSuggestions(resources, catalog)
      })

      expect(offered).toEqual([
        { resource: 'product', id: 'p-1', name: 'Pro', suggestion: 'pro_2' },
        {
          resource: 'product',
          id: 'p-2',
          name: 'Café Plan!',
          suggestion: 'cafe_plan',
        },
      ])
      const saves = api.requests.filter((request) => request.url === initUrl)
      expect(saves).toHaveLength(1)
      expect(await saves[0]!.json()).toEqual({
        external_ids: [
          { resource: 'product', id: 'p-1', external_id: 'pro_2' },
          { resource: 'product', id: 'p-2', external_id: 'cafe_plan' },
        ],
      })
      expect(result.status).toBe('written')
      if (result.status !== 'written') return
      expect(result.imported).toEqual({ meters: 0, benefits: 0, products: 3 })
      expect(result.keyed.map(({ external_id }) => external_id)).toEqual([
        'pro_2',
        'cafe_plan',
      ])
      expect(result.skipped).toEqual([unkeyed[3]])
      const written = JSON.parse(await read('polar.config.json'))
      expect(
        written.products.map((p: { external_id: string }) => p.external_id),
      ).toEqual(['pro', 'pro_2', 'cafe_plan'])
      expect(written.products[0]).not.toHaveProperty('description')
      expect(written.products[0]).not.toHaveProperty('deprecated')
    })

    test('does not enable config when naming is cancelled', async () => {
      const error = await failure(
        run({ format: 'json' }, () => Effect.die(new Error('cancelled'))),
      )

      expect(error.message).toBe('cancelled')
      expect(api.urls()).not.toContain(initUrl)
      await expect(read('polar.config.json')).rejects.toThrow()
    })

    test('renders the imported products as TypeScript', async () => {
      await run({ format: 'ts' })

      expect(await read('polar.config.ts')).toContain('cafe_plan: product(')
    })

    test('reports why the external IDs were rejected and writes nothing', async () => {
      api.routes[`POST ${initUrl}`] = Response.json(
        {
          detail: [
            {
              type: 'value_error',
              loc: ['body', 'external_ids', 1, 'external_id'],
              msg: 'Another product already has this external ID.',
            },
          ],
        },
        { status: 422 },
      )

      const error = await failure(run({ format: 'json' }))

      expect(error.message).toBe('Could not save the external IDs')
      expect(error.hint).toBe(
        'cafe_plan (product Café Plan!): Another product already has this external ID.',
      )
      await expect(read('polar.config.json')).rejects.toThrow()
    })
  })
})
