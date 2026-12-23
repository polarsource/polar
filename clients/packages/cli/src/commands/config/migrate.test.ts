import { describe, expect, test, vi } from 'vitest'
import { Cause, Effect, Exit } from 'effect'
import { migrate } from '@/commands/config/migrate'
import type {
  BillingConfigError,
  Migration,
  MigrationPreview,
  MigrationReview,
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
  past_due_subscriptions_count: 3,
  paused_subscriptions_count: 2,
  customers_count: 14,
}

const current: MigrationPreview = {
  subscriptions_count: 0,
  scheduled_subscriptions_count: 0,
  canceling_subscriptions_count: 0,
  changing_subscriptions_count: 0,
  past_due_subscriptions_count: 0,
  paused_subscriptions_count: 0,
  customers_count: 0,
}

const review = (
  preview: MigrationPreview,
  fields: Partial<MigrationReview> = {},
): MigrationReview => ({
  version: 'Summer pricing',
  preview,
  items: [],
  takes_effect: null,
  canceling_ends: null,
  ...fields,
})

const full = review(outdated, {
  items: [
    {
      ...current,
      resource: 'product',
      external_id: 'pro',
      name: 'Pro',
      subscriptions_count: 200,
    },
    {
      ...current,
      resource: 'product',
      external_id: 'starter',
      name: 'Starter',
      subscriptions_count: 12,
    },
    {
      ...current,
      resource: 'product',
      external_id: 'legacy',
      name: 'Legacy',
      canceling_subscriptions_count: 2,
    },
    {
      ...current,
      resource: 'meter',
      external_id: 'api_calls',
      name: 'API calls',
      customers_count: 14,
    },
  ],
  takes_effect: { first: '2026-12-19T10:00:00Z', last: '2027-11-30T10:00:00Z' },
  canceling_ends: {
    first: '2027-01-04T10:00:00Z',
    last: '2027-01-04T10:00:00Z',
  },
})

const started: Migration = {
  id: 'migration-2',
  catalog_id: 'catalog-2',
  status: 'running',
  switched_subscriptions_count: 0,
  pending_subscriptions_count: 0,
  subscriptions_count: 0,
  customers_count: 0,
  customer_ids: null,
  created_at: '2026-12-04T11:03:00Z',
  modified_at: null,
}

const completed: Migration = {
  id: 'migration-1',
  catalog_id: 'catalog-2',
  status: 'completed',
  switched_subscriptions_count: 0,
  pending_subscriptions_count: 0,
  subscriptions_count: 12,
  customers_count: 0,
  customer_ids: ['customer-1'],
  created_at: '2026-12-03T09:12:00Z',
  modified_at: null,
}

const run = async (
  reviewed: MigrationReview,
  args: ReadonlyArray<string> = [],
  options: Parameters<typeof runCli>[2] = {},
  migration: Migration = started,
) => {
  const previewed = vi.fn(
    (_organization: unknown, _customers: ReadonlyArray<string>) =>
      Effect.succeed(reviewed),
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
          reviewMigration: previewed,
          outdated: () => Effect.die('unused'),
          migrate: migrated,
          migrations: () => Effect.die('unused'),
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
  test('reviews what moves per product, then queues with --confirm', async () => {
    const { output, migrated, message } = await run(full, ['--confirm'])
    expect(message).toBeUndefined()
    expect(migrated).toEqual([[]])
    expect(output).toMatch(/Moving to +Summer pricing/)
    expect(output).toMatch(/Pro +200 subscriptions/)
    expect(output).toMatch(/Starter +12 subscriptions/)
    expect(output).not.toMatch(/Legacy/)
    expect(output).toMatch(/API calls +credits of 14 customers +│/)
    expect(output).toMatch(
      /Takes effect +2026-12-19 to 2027-11-30, at each renewal/,
    )
    expect(output).toMatch(/Canceling +2 subscriptions, end 2027-01-04/)
    expect(output).toMatch(/Scheduled changes +1 subscription/)
    expect(output).toMatch(/Past due +3 subscriptions/)
    expect(output).toMatch(/Paused +2 subscriptions/)
    expect(output).not.toContain('Already scheduled')
    expect(output).toMatch(
      /02 \/ Review the changes[\s\S]*Migrating[\s\S]*Takes effect[\s\S]*Not migrating/,
    )
    expect(output).toContain(
      "Customers aren't emailed, so let them know first if their price changes.",
    )
    expect(output).toContain('Queued the migration to Summer pricing')
    expect(output).toContain('03 / Next')
    expect(output).toContain(
      'Run polar config migrations to check its progress.',
    )
  })

  test('reviews counts when migrating some customers', async () => {
    const { output, previewed, migrated } = await run(review(outdated), [
      '--customer-id',
      'customer-1',
      '--customer-id',
      'customer-2',
      '--confirm',
    ])
    expect(previewed).toEqual([['customer-1', 'customer-2']])
    expect(migrated).toEqual([['customer-1', 'customer-2']])
    expect(output).toMatch(/Next renewal +212 subscriptions/)
    expect(output).toMatch(/Credits +credits of 14 customers/)
    expect(output).toMatch(/Canceling +2 subscriptions +│/)
    expect(output).not.toContain('Takes effect')
  })

  test('says one subscription switches at its renewal', async () => {
    const { output } = await run(
      review(
        { ...current, subscriptions_count: 1 },
        {
          takes_effect: {
            first: '2026-12-19T10:00:00Z',
            last: '2026-12-19T10:00:00Z',
          },
        },
      ),
      ['--confirm'],
    )
    expect(output).toMatch(/Takes effect +2026-12-19, at its renewal/)
  })

  test('has nothing to do when everyone is on the live catalog', async () => {
    const { output, migrated } = await run(review(current), ['--confirm'])
    expect(migrated).toEqual([])
    expect(output).toContain('Nothing to migrate for Acme (sandbox)')
    expect(output).not.toContain('Review the changes')
    expect(output).not.toContain("Customers aren't emailed")
  })

  test('queues after confirmation', async () => {
    const { terminal, migrated } = await run(full, [], {
      interactive: true,
      input: [...keys.type('y'), keys.enter],
    })
    expect(terminal).toContain('Queue the migration to Summer pricing?')
    expect(migrated).toEqual([[]])
  })

  test('leaves out the email warning when only credits move', async () => {
    const { output } = await run(review({ ...current, customers_count: 2 }), [
      '--confirm',
    ])
    expect(output).not.toContain('Next renewal')
    expect(output).not.toContain("Customers aren't emailed")
  })

  test('changes nothing when declined', async () => {
    const { output, migrated, message } = await run(full, [], {
      interactive: true,
      input: [...keys.type('n'), keys.enter],
    })
    expect(output).toMatch(/if their price changes\.\n$/)
    expect(migrated).toEqual([])
    expect(message).toBe('Migration cancelled, nothing changed')
  })

  test('needs --confirm when there is no terminal to ask', async () => {
    const { output, migrated, message } = await run(full)
    expect(migrated).toEqual([])
    expect(output).toMatch(/Pro +200 subscriptions/)
    expect(message).toBe('Confirmation needed to migrate Acme (sandbox)')
  })

  test('says queued even when the migration finished right away', async () => {
    const { output } = await run(full, ['--confirm'], {}, completed)
    expect(output).toContain('Queued the migration to Summer pricing')
  })

  test('prints the review and the migration as JSON', async () => {
    const { output } = await run(full, ['--confirm', '--json'])
    expect(JSON.parse(output)).toEqual({
      organization: acme,
      ...full,
      migration: started,
    })
  })
})
