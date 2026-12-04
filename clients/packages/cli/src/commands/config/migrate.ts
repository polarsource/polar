import { Effect, Option } from 'effect'
import { Command, Flag, Prompt } from 'effect/cli'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  BillingConfigError,
  MigrateOutput,
  type Migration,
  type MigrationPreview,
} from '@/schemas/BillingConfig'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import { plural } from '@/utils/billing-config/problems'
import { next, target } from '@/utils/billing-config/review'
import { type Say, output } from '@/utils/command'
import { confirm as confirmed, org } from '@/utils/flags'
import { Output } from '@/utils/output'
import { interactive } from '@/utils/prompt'
import { section } from '@/utils/sections'
import * as ui from '@/utils/ui'

const customers = Flag.String('customer-id').pipe(
  Flag.withDescription(
    'Only migrate the customer with this ID, to try it on one first. Repeatable',
  ),
  Flag.atLeast(0),
)

const status = Flag.Boolean('status').pipe(
  Flag.withDefault(false),
  Flag.withDescription(
    'Show the latest migrations and whether they are still running, without starting one',
  ),
)

const subscriptions = (count: number) => plural(count, 'subscription')

const nonZero = (count: number, label: string, detail: string) =>
  count > 0 ? [[label, `${subscriptions(count)}, ${detail}`] as const] : []

const summary = (
  organization: ActiveOrganization,
  preview: MigrationPreview,
) => {
  const staying = [
    ...nonZero(
      preview.canceling_subscriptions_count,
      'Canceling',
      'ending at their next renewal',
    ),
    ...nonZero(
      preview.changing_subscriptions_count,
      'Scheduled',
      'with a product or seat change scheduled',
    ),
  ]
  return [
    ...section(
      'Summary',
      ui.keyValue([
        ['Organization', organization.name],
        ['Environment', organization.environment],
      ]),
    ),
    ...section(
      'Moving to the live catalog',
      ui.keyValue([
        [
          'Next renewal',
          `${subscriptions(preview.subscriptions_count)} ${preview.subscriptions_count === 1 ? 'switches' : 'switch'} to the live version`,
        ],
        ...(preview.customers_count > 0
          ? [
              [
                'Now',
                `credit balances of ${plural(preview.customers_count, 'customer')} move to the live meters`,
              ] as const,
            ]
          : []),
        ...nonZero(
          preview.scheduled_subscriptions_count,
          'Already scheduled',
          'from an earlier migration or change',
        ),
      ]),
    ),
    ...(staying.length > 0
      ? section('Staying as they are', ui.keyValue(staying))
      : []),
  ]
}

const empty = (preview: MigrationPreview) =>
  preview.subscriptions_count === 0 && preview.customers_count === 0

const approve = (
  organization: ActiveOrganization,
  preview: MigrationPreview,
  json: boolean,
  confirmed: boolean,
) =>
  Effect.gen(function* () {
    if (confirmed) return
    if (json || !(yield* interactive)) {
      return yield* new BillingConfigError({
        message: `Confirmation needed to migrate ${target(organization)}`,
        hint: 'Pass --confirm to migrate without asking.',
      })
    }
    const accepted = yield* Prompt.run(
      Prompt.Confirm({
        message:
          preview.subscriptions_count > 0
            ? `Move ${subscriptions(preview.subscriptions_count)} of ${target(organization)} to the live catalog?`
            : `Move credit balances of ${target(organization)} to the live meters?`,
        initial: false,
      }),
    ).pipe(Effect.orElseSucceed(() => false))
    if (!accepted) {
      return yield* new BillingConfigError({
        message: 'Migration cancelled, nothing changed',
      })
    }
  })

const checkOn = () =>
  next(
    `${ui.INDENT}The migration keeps going after you close the terminal.\n${ui.INDENT}Run ${ui.command('polar config migrate --status')} to check progress.`,
  )

const render = (
  organization: ActiveOrganization,
  preview: MigrationPreview,
  migration: Migration | null,
) => {
  if (migration === null) {
    return empty(preview)
      ? [
          ui.blank,
          ui.success(`Nothing to migrate for ${target(organization)}`),
          ui.blank,
        ]
      : []
  }
  return migration.status === 'completed'
    ? [
        ui.blank,
        ui.success(`Migrated ${target(organization)} to the live catalog`),
        ui.blank,
      ]
    : [
        ui.blank,
        ui.success(`Migration started for ${target(organization)}`),
        ...checkOn(),
        ui.blank,
      ]
}

const started = (migration: Migration) =>
  `${migration.created_at.slice(0, 10)} ${migration.created_at.slice(11, 16)} UTC`

const counted = ({ subscriptions_count, customers_count }: Migration) => {
  const credits = `credits of ${plural(customers_count, 'customer')}`
  if (customers_count === 0) return subscriptions(subscriptions_count)
  if (subscriptions_count === 0) return credits
  return `${subscriptions(subscriptions_count)}, ${credits}`
}

const moved = (migration: Migration) => {
  const count = counted(migration)
  const only = migration.customer_ids
    ? ` (${plural(migration.customer_ids.length, 'customer')} only)`
    : ''
  return migration.status === 'completed'
    ? `${count}${only} · ${ui.green('done')}`
    : `${count} so far${only} · ${ui.yellow('running')}`
}

const renderStatus = (
  organization: ActiveOrganization,
  migrations: ReadonlyArray<Migration>,
) =>
  migrations.length === 0
    ? [
        ui.blank,
        ui.step(`No migrations for ${target(organization)} yet`),
        ui.blank,
      ]
    : [
        ...section(
          'Migrations',
          ui.keyValue(
            migrations.map((migration) => [
              started(migration),
              moved(migration),
            ]),
          ),
        ),
        ui.blank,
      ]

interface Flags {
  readonly org: Option.Option<string>
  readonly confirmed: boolean
  readonly customers: ReadonlyArray<string>
  readonly status: boolean
}

export const migrate = Command.make('migrate', {
  org,
  confirmed,
  customers,
  status,
}).pipe(
  Command.withDescription(
    'Move customers on older catalog versions to the live one. Each subscription switches to the live version of its product at its next renewal, without an email to the customer, and credit balances that no subscription uses move to the live meters right away. Canceling subscriptions and those with a pending change stay as they are. The migration keeps going after you close the terminal: use --status to check progress',
  ),
  Command.withExamples([
    {
      command: 'polar config migrate',
      description: 'Show what would move, then migrate after confirmation',
    },
    {
      command: 'polar config migrate --customer-id <id> --confirm',
      description: 'Migrate a single customer without asking',
    },
    {
      command: 'polar config migrate --status',
      description: 'Check whether a migration is still running',
    },
  ]),
  output({
    result: MigrateOutput,
    run: ({ org, confirmed, customers, status }: Flags, { say }: Say) =>
      Effect.gen(function* () {
        const billing = yield* BillingConfig
        const { json } = yield* Output
        const organization = yield* (yield* Organizations).resolve(
          Option.getOrUndefined(org),
        )
        if (status) {
          return {
            organization,
            migrations: yield* billing.migrations(organization),
          }
        }
        const preview = yield* billing.previewMigration(organization, customers)
        yield* say(summary(organization, preview))
        if (empty(preview)) {
          return { organization, preview, migration: null }
        }
        yield* approve(organization, preview, json, confirmed)
        const migration = yield* billing.migrate(organization, customers)
        return { organization, preview, migration }
      }),
    render: (result) =>
      'migrations' in result
        ? renderStatus(result.organization, result.migrations)
        : render(result.organization, result.preview, result.migration),
    telemetry: (result) => ({
      config_status:
        'migrations' in result
          ? 'status'
          : (result.migration?.status ?? 'previewed'),
    }),
  }),
)
