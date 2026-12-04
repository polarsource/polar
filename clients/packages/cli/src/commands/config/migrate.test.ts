import { describe, expect, test, vi } from 'vitest'
import { Cause, Effect, Exit } from 'effect'
import { migrate } from '@/commands/config/migrate'
import type {
  BillingConfigError,
  Migration,
  MigrationPreview,
} from '@/schemas/BillingConfig'
import { Auth } from '@/services/auth'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import { keys, runCli, stripAnsi } from '@/utils/test-utils/cli'
import { fakeAuth, fakeOrganizations } from '@/utils/test-utils/services'

const acme = {
  id: 'org-1',
  name: 'Acme',
  slug: 'acme',
  environment: 'sandbox' as const,
}

const outdated: MigrationPreview = {
  subscriptions_count: 212,
  scheduled_subscriptions_count: 40,
  canceling_subscriptions_count: 2,
  changing_subscriptions_count: 1,
  customers_count: 14,
}

const current: MigrationPreview = {
  subscriptions_count: 0,
  scheduled_subscriptions_count: 0,
  canceling_subscriptions_count: 0,
  changing_subscriptions_count: 0,
  customers_count: 0,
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
  preview: MigrationPreview,
  args: ReadonlyArray<string> = [],
  options: Parameters<typeof runCli>[2] = {},
  migration: Migration = started,
  migrations: ReadonlyArray<Migration> = [],
) => {
  const previewed = vi.fn(
    (_organization: unknown, _customers: ReadonlyArray<string>) =>
      Effect.succeed(preview),
  )
  const migrated = vi.fn(
    (_organization: unknown, _customers: ReadonlyArray<string>) =>
      Effect.succeed(migration),
  )
  const cli = runCli(migrate, args, options)
  const exit = await Effect.runPromiseExit(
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
          previewMigration: previewed,
          migrate: migrated,
          migrations: () => Effect.succeed(migrations),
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
  return {
    output: stripAnsi(cli.output()),
    terminal: stripAnsi(cli.terminal()),
    previewed: previewed.mock.calls.map(([, customers]) => customers),
    migrated: migrated.mock.calls.map(([, customers]) => customers),
    message: Exit.isFailure(exit)
      ? (Cause.squash(exit.cause) as BillingConfigError).message
      : undefined,
  }
}

describe('polar config migrate', () => {
  test('shows what moves, then starts the migration with --confirm', async () => {
    const { output, migrated, message } = await run(outdated, ['--confirm'])
    expect(message).toBeUndefined()
    expect(migrated).toEqual([[]])
    expect(output).toMatch(
      /Next renewal +212 subscriptions switch to the live version/,
    )
    expect(output).toMatch(
      /Now +credit balances of 14 customers move to the live meters/,
    )
    expect(output).toMatch(
      /Already scheduled {2}40 subscriptions, from an earlier migration or change/,
    )
    expect(output).toMatch(
      /Canceling {2}2 subscriptions, ending at their next renewal/,
    )
    expect(output).toMatch(
      /Scheduled {2}1 subscription, with a product or seat change scheduled/,
    )
    expect(output).toContain('Migration started for Acme (sandbox)')
    expect(output).toContain('04 / Next')
    expect(output).toContain(
      'The migration keeps going after you close the terminal.',
    )
    expect(output).toContain(
      'Run polar config migrate --status to check progress.',
    )
  })

  test('migrates only the given customers', async () => {
    const { previewed, migrated } = await run(outdated, [
      '--customer-id',
      'customer-1',
      '--customer-id',
      'customer-2',
      '--confirm',
    ])
    expect(previewed).toEqual([['customer-1', 'customer-2']])
    expect(migrated).toEqual([['customer-1', 'customer-2']])
  })

  test('has nothing to do when everyone is on the live catalog', async () => {
    const { output, migrated } = await run(current, ['--confirm'])
    expect(migrated).toEqual([])
    expect(output).toContain('Nothing to migrate for Acme (sandbox)')
    expect(output).not.toContain('Already scheduled')
    expect(output).not.toMatch(/Now +credit balances/)
    expect(output).not.toContain('Staying as they are')
  })

  test('migrates after confirmation', async () => {
    const { terminal, migrated } = await run(outdated, [], {
      interactive: true,
      input: [...keys.type('y'), keys.enter],
    })
    expect(terminal).toContain(
      'Move 212 subscriptions of Acme (sandbox) to the live catalog?',
    )
    expect(migrated).toEqual([[]])
  })

  test('asks about credits when no subscription moves', async () => {
    const { terminal, migrated } = await run(
      { ...current, customers_count: 2 },
      [],
      { interactive: true, input: [...keys.type('y'), keys.enter] },
    )
    expect(terminal).toContain(
      'Move credit balances of Acme (sandbox) to the live meters?',
    )
    expect(migrated).toEqual([[]])
  })

  test('changes nothing when declined', async () => {
    const { migrated, message } = await run(outdated, [], {
      interactive: true,
      input: [...keys.type('n'), keys.enter],
    })
    expect(migrated).toEqual([])
    expect(message).toBe('Migration cancelled, nothing changed')
  })

  test('needs --confirm when there is no terminal to ask', async () => {
    const { output, migrated, message } = await run(outdated)
    expect(migrated).toEqual([])
    expect(output).toMatch(
      /Next renewal +212 subscriptions switch to the live version/,
    )
    expect(message).toBe('Confirmation needed to migrate Acme (sandbox)')
  })

  test('says when the migration finished right away', async () => {
    const { output } = await run(outdated, ['--confirm'], {}, completed)
    expect(output).toContain('Migrated Acme (sandbox) to the live catalog')
    expect(output).not.toContain('--status')
  })

  test('lists the migrations with --status, without starting one', async () => {
    const { output, previewed, migrated } = await run(
      outdated,
      ['--status'],
      {},
      started,
      [
        { ...started, subscriptions_count: 4830, customers_count: 14 },
        completed,
      ],
    )
    expect(previewed).toEqual([])
    expect(migrated).toEqual([])
    expect(output.replace(/\s*│\s*/g, ' ')).toMatch(
      /2026-12-04 11:03 UTC {2}4830 subscriptions, credits of 14 customers so far +· running/,
    )
    expect(output).toMatch(
      /2026-12-03 09:12 UTC {2}12 subscriptions \(1 customer only\) · done/,
    )
  })

  test('shows credit-only migrations by their customers', async () => {
    const { output } = await run(outdated, ['--status'], {}, started, [
      { ...started, subscriptions_count: 0, customers_count: 14 },
    ])
    expect(output).toMatch(
      /2026-12-04 11:03 UTC {2}credits of 14 customers so far +· running/,
    )
  })

  test('says when there are no migrations yet', async () => {
    const { output } = await run(outdated, ['--status'])
    expect(output).toContain('No migrations for Acme (sandbox) yet')
  })

  test('prints the migrations as JSON with --status', async () => {
    const { output } = await run(
      outdated,
      ['--status', '--json'],
      {},
      started,
      [completed],
    )
    expect(JSON.parse(output)).toEqual({
      organization: acme,
      migrations: [completed],
    })
  })

  test('prints the preview and the migration as JSON', async () => {
    const { output } = await run(outdated, ['--confirm', '--json'])
    expect(JSON.parse(output)).toEqual({
      organization: acme,
      preview: outdated,
      migration: started,
    })
  })
})
