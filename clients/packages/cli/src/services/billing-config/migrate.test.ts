import { beforeEach, describe, expect, test } from 'vitest'
import { Effect } from 'effect'
import type { ActiveOrganization } from '@/schemas/Auth'
import { Auth } from '@/services/auth'
import { migrate, previewMigration } from '@/services/billing-config/migrate'
import { authenticatedClient } from '@/services/client'
import { fakeHttp } from '@/utils/test-utils/http'
import { fakeAuth } from '@/utils/test-utils/services'

const migrationsUrl = 'https://sandbox-api.polar.sh/v1/catalogs/migrations/'

const acme: ActiveOrganization = {
  id: 'org-1',
  name: 'Acme',
  slug: 'acme',
  environment: 'sandbox',
}

const preview = {
  dry_run: true,
  subscriptions_count: 2,
  skipped_subscriptions_count: 1,
  customers_count: 0,
  products: [
    {
      product_id: 'product-1',
      external_id: 'pro',
      name: 'Pro',
      subscriptions_count: 2,
    },
  ],
}

const running = {
  id: 'migration-1',
  status: 'running',
  subscriptions_count: 0,
  customers_count: 0,
}

let api: ReturnType<typeof fakeHttp>

beforeEach(() => {
  api = fakeHttp()
})

const run = <A>(
  call: typeof migrate | typeof previewMigration,
  customerIds: ReadonlyArray<string> = [],
) =>
  Effect.runPromise(
    Effect.gen(function* () {
      const clients = {
        sandbox: yield* authenticatedClient('sandbox'),
        production: yield* authenticatedClient('production'),
        local: yield* authenticatedClient('local'),
      }
      return (yield* call(clients)(acme, customerIds)) as A
    }).pipe(
      Effect.provide(api.layer),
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

describe('previewMigration', () => {
  test('asks for a dry run of the given customers', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(preview)

    const result = await run(previewMigration, ['customer-1'])

    expect(result).toMatchObject({ subscriptions_count: 2 })
    expect(api.requests[0]?.headers.get('Polar-Organization')).toBe('org-1')
    expect(api.requests[0]?.headers.get('Polar-Version')).toBe('2027-01')
    expect(await api.requests[0]?.json()).toEqual({
      dry_run: true,
      customer_ids: ['customer-1'],
    })
  })

  test('reports a migration that is already running', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(
      { error: 'CatalogMigrationRunning', detail: 'Running.' },
      { status: 409 },
    )

    const error = await failure(run(previewMigration))

    expect(error.message).toBe('A migration is already running for Acme')
  })

  test('reports an organization without a live catalog', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(
      { error: 'NoLiveCatalog', detail: 'No live catalog.' },
      { status: 409 },
    )

    const error = await failure(run(previewMigration))

    expect(error.message).toBe('Acme has no live catalog')
    expect(error.hint).toBe('Run polar config publish first.')
  })
})

describe('migrate', () => {
  test('starts the migration and waits for it to complete', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(running, {
      status: 201,
    })
    api.routes[`GET ${migrationsUrl}migration-1`] = Response.json({
      ...running,
      status: 'completed',
      subscriptions_count: 2,
    })

    const result = await run(migrate)

    expect(result).toMatchObject({
      status: 'completed',
      subscriptions_count: 2,
    })
    expect(await api.requests[0]?.json()).toEqual({ dry_run: false })
  })
})
