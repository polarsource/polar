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
  past_due_subscriptions_count: 0,
  paused_subscriptions_count: 0,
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
          reviewMigration: () => Effect.die('unused'),
          outdated: () => Effect.die('unused'),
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
  const rows = (output: string) =>
    output
      .split('\n')
      .filter((line) => line.startsWith('  │  '))
      .map((line) => line.slice(5, -1).trimEnd())

  test('lists the latest migrations with their progress', async () => {
    const { output, limits } = await run(
      [],
      [
        { ...scheduling, modified_at: new Date().toISOString() },
        switching,
        completed,
      ],
    )
    expect(output).toContain('02 / Migrations')
    expect(rows(output).slice(2)).toEqual([
      '   Started     Version         Progress            Notes',
      '●  2026-12-16  Summer pricing  80 so far',
      '◐  2026-12-07  Untitled        40 of 120 switched  credits of 2 customers',
      '✔  2026-12-05  Untitled        1 of 1 switched     1 customer only',
    ])
    expect(limits).toEqual([10])
  })

  test('says when a migration stopped making progress', async () => {
    const { output } = await run([], [scheduling])
    expect(rows(output)).toContain(
      '▲  2026-12-16  Summer pricing  80 so far, stalled',
    )
  })

  test('says when a migration moved nothing', async () => {
    const { output } = await run(
      [],
      [
        { ...completed, switched_subscriptions_count: 0, customer_ids: null },
        {
          ...completed,
          switched_subscriptions_count: 0,
          customers_count: 3,
          customer_ids: null,
        },
      ],
    )
    expect(rows(output).slice(3)).toEqual([
      '✔  2026-12-05  Untitled  Nothing moved',
      '✔  2026-12-05  Untitled  No subscriptions  credits of 3 customers',
    ])
  })

  test('counts what is still on older versions and points to migrate', async () => {
    const { output } = await run([], [completed], { outdated })
    expect(rows(output)).toContain(
      'On older versions  7 subscriptions, credits of 2 customers',
    )
    expect(output).toContain(
      'Run polar config migrate to move 7 subscriptions on older versions.',
    )
  })

  test('leaves out the older versions row when nothing is left', async () => {
    const { output } = await run([], [completed], {
      outdated: { ...outdated, subscriptions_count: 0, customers_count: 0 },
    })
    expect(output).not.toContain('On older versions')
    expect(output).not.toContain('03 / Next')
  })

  test('passes the limit', async () => {
    const { limits } = await run(['--limit', '3'], [completed])
    expect(limits).toEqual([3])
  })

  test('refuses a limit below 1', async () => {
    const error = await run(['--limit', '0'], [completed]).catch(
      (error: unknown) => error,
    )
    expect(error).toMatchObject({
      errors: [
        {
          message:
            'Invalid value for flag --limit: "0". Expected a number of 1 or more',
        },
      ],
    })
  })

  test('says when there are no migrations yet', async () => {
    const { output } = await run([], [], { outdated })
    expect(output).toContain('On older versions')
    expect(output).toContain('No migrations yet')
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
