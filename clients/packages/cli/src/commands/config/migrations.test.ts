import { describe, expect, test } from 'vitest'
import { Effect } from 'effect'
import { migrations } from '@/commands/config/migrations'
import type {
  CatalogVersion,
  Migration,
  MigrationPreview,
  Migrations,
} from '@/schemas/BillingConfig'
import { Auth } from '@/services/auth'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import { runCli, stripAnsi } from '@/utils/test-utils/cli'
import { fakeAuth, fakeOrganizations } from '@/utils/test-utils/services'

const acme = {
  id: 'org-1',
  name: 'Acme',
  slug: 'acme',
  environment: 'sandbox' as const,
}

const scheduling: Migration = {
  id: 'migration-3',
  catalog_id: 'catalog-3',
  status: 'running',
  subscriptions_count: 80,
  switched_subscriptions_count: 0,
  pending_subscriptions_count: 80,
  customers_count: 0,
  customer_ids: null,
  created_at: '2026-12-16T10:30:00Z',
  modified_at: null,
}

const switching: Migration = {
  id: 'migration-2',
  catalog_id: 'catalog-2',
  status: 'completed',
  subscriptions_count: 120,
  switched_subscriptions_count: 40,
  pending_subscriptions_count: 80,
  customers_count: 2,
  customer_ids: null,
  created_at: '2026-12-07T13:02:00Z',
  modified_at: null,
}

const completed: Migration = {
  id: 'migration-1',
  catalog_id: 'catalog-2',
  status: 'completed',
  subscriptions_count: 1,
  switched_subscriptions_count: 1,
  pending_subscriptions_count: 0,
  customers_count: 0,
  customer_ids: ['customer-1'],
  created_at: '2026-12-05T08:10:00Z',
  modified_at: null,
}

const catalogs: ReadonlyArray<CatalogVersion> = [
  { id: 'catalog-3', name: 'Summer pricing', status: 'live' },
  { id: 'catalog-2', name: null, status: 'archived' },
]

const outdated: MigrationPreview = {
  subscriptions_count: 7,
  scheduled_subscriptions_count: 80,
  canceling_subscriptions_count: 1,
  changing_subscriptions_count: 0,
  customers_count: 2,
}

const run = async (
  args: ReadonlyArray<string>,
  items: ReadonlyArray<Migration>,
  state: Partial<Migrations> = {},
) => {
  const limits: number[] = []
  const cli = runCli(migrations, args)
  await Effect.runPromise(
    cli.effect.pipe(
      Effect.provideService(
        BillingConfig,
        BillingConfig.of({
          reset: () => Effect.die('unused'),
          generate: () => Effect.die('unused'),
          load: () => Effect.die('unused'),
          plan: () => Effect.die('unused'),
          apply: () => Effect.die('unused'),
          deprecations: () => Effect.die('unused'),
          prune: () => Effect.die('unused'),
          catalogs: () => Effect.die('unused'),
          publish: () => Effect.die('unused'),
          previewMigration: () => Effect.die('unused'),
          migrate: () => Effect.die('unused'),
          migrations: (_, limit) => {
            limits.push(limit)
            return Effect.succeed({
              migrations: items,
              outdated: null,
              catalogs,
              ...state,
            })
          },
          init: () => Effect.die('unused'),
          install: () => Effect.die('unused'),
          disable: () => Effect.die('unused'),
        }),
      ),
      Effect.provideService(Auth, fakeAuth().auth),
      Effect.provideService(
        Organizations,
        fakeOrganizations({
          items: [acme],
          selected: { id: acme.id, environment: acme.environment },
        }).organizations,
      ),
    ),
  )
  return { output: stripAnsi(cli.output()), limits }
}

process.env['TZ'] = 'Europe/Stockholm'

describe('polar config migrations', () => {
  test('lists the latest migrations with their progress', async () => {
    const { output, limits } = await run(
      [],
      [
        { ...scheduling, modified_at: new Date().toISOString() },
        switching,
        completed,
      ],
    )
    expect(output).toContain(
      [
        '  MIGRATIONS',
        '                    To              Status      Switched   Credits      Scope',
        '  2026-12-16 11:30  Summer pricing  scheduling  80 so far  —            all',
        '  2026-12-07 14:02  Untitled        at renewal  40 / 120   2 customers  all',
        '  2026-12-05 09:10  Untitled        done        1 / 1      —            1 customer',
      ].join('\n'),
    )
    expect(limits).toEqual([10])
  })

  test('says when a migration stopped making progress', async () => {
    const { output } = await run([], [scheduling])
    expect(output).toMatch(/Summer pricing {2}stalled {2}80 so far/)
  })

  test('shows a dash when a migration switched nothing', async () => {
    const { output } = await run(
      [],
      [{ ...completed, switched_subscriptions_count: 0, customer_ids: null }],
    )
    expect(output).toMatch(/Untitled {2}done {4}— {9}— {8}all/)
  })

  test('counts what is still on older versions', async () => {
    const { output } = await run([], [completed], { outdated })
    expect(output).toContain(
      [
        '  OUTDATED',
        '  Subscriptions  7 on older versions',
        '  Credits        2 customers',
      ].join('\n'),
    )
  })

  test('hides the older versions when nothing is left', async () => {
    const { output } = await run([], [completed], {
      outdated: { ...outdated, subscriptions_count: 0, customers_count: 0 },
    })
    expect(output).not.toContain('OUTDATED')
  })

  test('passes the limit', async () => {
    const { limits } = await run(['--limit', '3'], [completed])
    expect(limits).toEqual([3])
  })

  test('says when there are no migrations yet', async () => {
    const { output } = await run([], [], { outdated })
    expect(output).toContain('OUTDATED')
    expect(output).toContain('No migrations for Acme (sandbox) yet')
  })

  test('prints the migrations as JSON', async () => {
    const { output } = await run(['--json'], [completed], { outdated })
    expect(JSON.parse(output)).toEqual({
      organization: acme,
      migrations: [completed],
      outdated,
      catalogs,
    })
  })
})
