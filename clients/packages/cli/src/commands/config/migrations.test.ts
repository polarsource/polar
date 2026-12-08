import { describe, expect, test } from 'vitest'
import { Effect } from 'effect'
import { migrations } from '@/commands/config/migrations'
import type { Migration } from '@/schemas/BillingConfig'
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

const started: Migration = {
  id: 'migration-2',
  status: 'running',
  subscriptions_count: 0,
  customers_count: 0,
  customer_ids: null,
  created_at: '2026-12-04T11:03:00Z',
}

const completed: Migration = {
  id: 'migration-1',
  status: 'completed',
  subscriptions_count: 12,
  customers_count: 0,
  customer_ids: ['customer-1'],
  created_at: '2026-12-03T09:12:00Z',
}

const run = async (
  args: ReadonlyArray<string>,
  items: ReadonlyArray<Migration>,
) => {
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
          migrations: () => Effect.succeed(items),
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
  return { output: stripAnsi(cli.output()) }
}

process.env['TZ'] = 'Europe/Stockholm'

describe('polar config migrations', () => {
  test('lists the latest migrations', async () => {
    const { output } = await run(
      [],
      [
        { ...started, subscriptions_count: 4830, customers_count: 14 },
        completed,
      ],
    )
    expect(output).toMatch(/ {2}Migrations\n {2}2026-12-04 12:03 /)
    expect(output).toMatch(
      /2026-12-04 12:03 {2}running {2}4830 subscriptions, credits of 14 customers so far/,
    )
    expect(output).toMatch(
      /2026-12-03 10:12 {2}done {5}12 subscriptions \(1 customer only\)/,
    )
  })

  test('shows credit-only migrations by their customers', async () => {
    const { output } = await run(
      [],
      [{ ...started, subscriptions_count: 0, customers_count: 14 }],
    )
    expect(output).toMatch(
      /2026-12-04 12:03 {2}running {2}credits of 14 customers so far/,
    )
  })

  test('says when there are no migrations yet', async () => {
    const { output } = await run([], [])
    expect(output).toContain('No migrations for Acme (sandbox) yet')
  })

  test('prints the migrations as JSON', async () => {
    const { output } = await run(['--json'], [completed])
    expect(JSON.parse(output)).toEqual({
      organization: acme,
      migrations: [completed],
    })
  })
})
