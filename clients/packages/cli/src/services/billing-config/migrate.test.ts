import { beforeEach, describe, expect, test } from 'vitest'
import { Effect } from 'effect'
import type { ActiveOrganization } from '@/schemas/Auth'
import { Auth } from '@/services/auth'
import {
  migrate,
  migrations,
  outdated,
  reviewMigration,
} from '@/services/billing-config/migrate'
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
  scheduled_subscriptions_count: 0,
  canceling_subscriptions_count: 1,
  changing_subscriptions_count: 0,
  past_due_subscriptions_count: 0,
  paused_subscriptions_count: 0,
  customers_count: 0,
}

const running = {
  id: 'migration-1',
  catalog_id: 'catalog-2',
  status: 'running',
  subscriptions_count: 0,
  switched_subscriptions_count: 0,
  pending_subscriptions_count: 0,
  customers_count: 0,
  customer_ids: null,
  created_at: '2026-12-04T11:03:00Z',
  modified_at: null,
}

let api: ReturnType<typeof fakeHttp>

beforeEach(() => {
  api = fakeHttp()
})

const run = <A>(
  call: typeof migrate | typeof reviewMigration,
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

describe('migrate', () => {
  test('starts the migration without waiting for it', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(running, {
      status: 201,
    })

    const result = await run(migrate)

    expect(result).toMatchObject({ status: 'running' })
    expect(api.requests).toHaveLength(1)
    expect(await api.requests[0]?.json()).toEqual({ dry_run: false })
  })
})

describe('migrations', () => {
  const catalogs = {
    items: [{ id: 'catalog-2', name: 'Summer', status: 'live' }],
    pagination: { total_count: 1, max_page: 1 },
  }
  const runList = () =>
    Effect.runPromise(
      Effect.gen(function* () {
        const clients = {
          sandbox: yield* authenticatedClient('sandbox'),
          production: yield* authenticatedClient('production'),
          local: yield* authenticatedClient('local'),
        }
        return yield* migrations(clients)(acme, 5)
      }).pipe(
        Effect.provide(api.layer),
        Effect.provideService(Auth, fakeAuth({ environment: 'sandbox' }).auth),
      ),
    )

  beforeEach(() => {
    api.routes[`GET ${migrationsUrl}?limit=5`] = Response.json({
      items: [running],
      pagination: { total_count: 1, max_page: 1 },
    })
    api.routes[
      `GET https://sandbox-api.polar.sh/v1/catalogs/?status=live&status=archived&status=draft&limit=100`
    ] = Response.json(catalogs)
  })

  test('lists the migrations with what is still outdated and the versions', async () => {
    api.routes[`GET https://sandbox-api.polar.sh/v1/catalogs/outdated`] =
      Response.json({ ...preview, dry_run: undefined, items: [] })

    const result = await runList()

    expect(result).toEqual({
      migrations: [running],
      outdated: {
        subscriptions_count: 2,
        scheduled_subscriptions_count: 0,
        canceling_subscriptions_count: 1,
        changing_subscriptions_count: 0,
        past_due_subscriptions_count: 0,
        paused_subscriptions_count: 0,
        customers_count: 0,
      },
      catalogs: catalogs.items,
    })
    expect(api.requests[0]?.headers.get('Polar-Version')).toBe('2027-01')
    expect(
      api.requests.map((request) => request.headers.get('Polar-Organization')),
    ).toEqual(['org-1', 'org-1', 'org-1'])
  })

  test('has nothing outdated without a live catalog', async () => {
    api.routes[`GET https://sandbox-api.polar.sh/v1/catalogs/outdated`] =
      Response.json(
        { error: 'NoLiveCatalog', detail: 'No live catalog.' },
        { status: 409 },
      )

    const result = await runList()

    expect(result.outdated).toBeNull()
  })
})

describe('reviewMigration', () => {
  const base = 'https://sandbox-api.polar.sh/v1'
  const outdatedSubscriptions = (outcome: string, page: number) =>
    `GET ${base}/catalogs/outdated/subscriptions?outcome=${outcome}&page=${page}&limit=1`
  const renewal = (date: string, total: number) =>
    Response.json({
      items: [{ current_period_end: date }],
      pagination: { total_count: total, max_page: total },
    })

  const latest = (items: ReadonlyArray<unknown>) => {
    api.routes[`GET ${migrationsUrl}?limit=1`] = Response.json({
      items,
      pagination: { total_count: items.length, max_page: 1 },
    })
  }

  beforeEach(() => {
    latest([{ ...running, status: 'completed' }])
    api.routes[
      `GET ${base}/catalogs/?organization_id=org-1&status=draft&status=live`
    ] = Response.json({
      items: [{ id: 'catalog-2', name: 'Summer pricing', status: 'live' }],
    })
  })

  test('reads the outdated summary, its items and the renewal dates', async () => {
    const pro = {
      resource: 'product',
      external_id: 'pro',
      name: 'Pro',
      live_item_id: 'product-2',
      subscriptions_count: 2,
      scheduled_subscriptions_count: 0,
      canceling_subscriptions_count: 1,
      changing_subscriptions_count: 0,
      past_due_subscriptions_count: 0,
      paused_subscriptions_count: 0,
      customers_count: 0,
    }
    api.routes[`GET ${base}/catalogs/outdated`] = Response.json({
      ...preview,
      dry_run: undefined,
      items: [pro],
    })
    api.routes[outdatedSubscriptions('switch_at_renewal', 1)] = renewal(
      '2026-12-19T10:00:00Z',
      2,
    )
    api.routes[outdatedSubscriptions('switch_at_renewal', 2)] = renewal(
      '2027-11-30T10:00:00Z',
      2,
    )
    api.routes[outdatedSubscriptions('canceling', 1)] = renewal(
      '2027-01-04T10:00:00Z',
      1,
    )

    const result = await run(reviewMigration)

    expect(result).toEqual({
      version: 'Summer pricing',
      preview: {
        subscriptions_count: 2,
        scheduled_subscriptions_count: 0,
        canceling_subscriptions_count: 1,
        changing_subscriptions_count: 0,
        past_due_subscriptions_count: 0,
        paused_subscriptions_count: 0,
        customers_count: 0,
      },
      items: [
        {
          resource: 'product',
          external_id: 'pro',
          name: 'Pro',
          subscriptions_count: 2,
          scheduled_subscriptions_count: 0,
          canceling_subscriptions_count: 1,
          changing_subscriptions_count: 0,
          past_due_subscriptions_count: 0,
          paused_subscriptions_count: 0,
          customers_count: 0,
        },
      ],
      takes_effect: {
        first: '2026-12-19T10:00:00Z',
        last: '2027-11-30T10:00:00Z',
      },
      canceling_ends: {
        first: '2027-01-04T10:00:00Z',
        last: '2027-01-04T10:00:00Z',
      },
    })
    expect(api.urls()).not.toContain(
      `${base}/catalogs/outdated/subscriptions?outcome=canceling&page=2&limit=1`,
    )
  })

  test('asks for a dry run of the given customers', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(preview)

    const result = await run(reviewMigration, ['customer-1'])

    expect(result).toMatchObject({
      version: 'Summer pricing',
      preview: { subscriptions_count: 2 },
      items: [],
      takes_effect: null,
      canceling_ends: null,
    })
    const dryRun = api.requests.find((request) => request.method === 'POST')
    expect(dryRun?.headers.get('Polar-Organization')).toBe('org-1')
    expect(dryRun?.headers.get('Polar-Version')).toBe('2027-01')
    expect(await dryRun?.json()).toEqual({
      dry_run: true,
      customer_ids: ['customer-1'],
    })
  })

  test('reports a running migration from the dry run', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(
      { error: 'CatalogMigrationRunning', detail: 'Running.' },
      { status: 409 },
    )

    const error = await failure(run(reviewMigration, ['customer-1']))

    expect(error.message).toBe('A migration is already running for Acme')
    expect(error.hint).toBe(
      'Run polar config migrations to list the latest migrations and check their progress.',
    )
  })

  test('reports no live catalog from the dry run', async () => {
    api.routes[`POST ${migrationsUrl}`] = Response.json(
      { error: 'NoLiveCatalog', detail: 'No live catalog.' },
      { status: 409 },
    )

    const error = await failure(run(reviewMigration, ['customer-1']))

    expect(error.message).toBe('Acme has no live catalog')
    expect(error.hint).toBe('Run polar config publish first.')
  })

  test('reports an organization without a live catalog', async () => {
    api.routes[`GET ${base}/catalogs/outdated`] = Response.json(
      { error: 'NoLiveCatalog', detail: 'No live catalog.' },
      { status: 409 },
    )

    const error = await failure(run(reviewMigration))

    expect(error.message).toBe('Acme has no live catalog')
  })
})

describe('outdated', () => {
  const read = () =>
    Effect.runPromise(
      Effect.gen(function* () {
        const clients = {
          sandbox: yield* authenticatedClient('sandbox'),
          production: yield* authenticatedClient('production'),
          local: yield* authenticatedClient('local'),
        }
        return yield* outdated(clients)(acme)
      }).pipe(
        Effect.provide(api.layer),
        Effect.provideService(Auth, fakeAuth({ environment: 'sandbox' }).auth),
      ),
    )
  const url = 'GET https://sandbox-api.polar.sh/v1/catalogs/outdated'

  test('counts what is still on older versions', async () => {
    api.routes[url] = Response.json({ ...preview, items: [] })

    expect(await read()).toMatchObject({ subscriptions_count: 2 })
  })

  test('has nothing without a live catalog', async () => {
    api.routes[url] = Response.json(
      { error: 'NoLiveCatalog', detail: 'No live catalog.' },
      { status: 409 },
    )

    expect(await read()).toBeNull()
  })
})
