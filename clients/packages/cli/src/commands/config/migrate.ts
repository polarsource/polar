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
import { heading, section } from '@/utils/sections'
import * as ui from '@/utils/ui'

const customers = Flag.String('customer-id').pipe(
  Flag.withDescription(
    'Only migrate the customer with this ID, to try it on one first. Repeatable',
  ),
  Flag.atLeast(0),
)

const subscriptions = (count: number) => plural(count, 'subscription')

const nonZero = (count: number, label: string, detail: string) =>
  count > 0 ? [[label, `${subscriptions(count)} ${detail}`] as const] : []

const group = (
  title: string,
  rows: ReadonlyArray<readonly [string, string]>,
  lines: ReadonlyArray<string>,
) =>
  rows.length > 0
    ? [heading(title), ...lines.map((line) => `${ui.INDENT}${line}`)]
    : []

const summary = (
  organization: ActiveOrganization,
  preview: MigrationPreview,
) => {
  const their = preview.subscriptions_count === 1 ? 'its' : 'their'
  const migrating = [
    ...(preview.subscriptions_count > 0
      ? [
          [
            'Next renewal',
            `${subscriptions(preview.subscriptions_count)} will switch on ${their} next cycle`,
          ] as const,
        ]
      : []),
    ...(preview.customers_count > 0
      ? [
          [
            'Immediately',
            `${plural(preview.customers_count, 'customer')} with a meter balance not tied to a subscription`,
          ] as const,
        ]
      : []),
    ...nonZero(
      preview.scheduled_subscriptions_count,
      'Already scheduled',
      'from an earlier migration or change',
    ),
  ]
  const notMigrating = [
    ...nonZero(
      preview.canceling_subscriptions_count,
      'Canceled',
      'canceling at period end',
    ),
    ...nonZero(
      preview.changing_subscriptions_count,
      'Scheduled changes',
      'with scheduled changes',
    ),
  ]
  const lines = ui.keyValue([...migrating, ...notMigrating]).split('\n')
  const changes = [
    ...group('Migrating', migrating, lines.slice(0, migrating.length)),
    ...(migrating.length > 0 && notMigrating.length > 0 ? [ui.blank] : []),
    ...group('Not migrating', notMigrating, lines.slice(migrating.length)),
  ]
  return [
    ...section(
      'Summary',
      ui.keyValue([
        ['Organization', organization.name],
        ['Environment', organization.environment],
      ]),
    ),
    ...(changes.length > 0
      ? section('Review the changes', changes.join('\n'))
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
            : `Move credits outside a subscription of ${target(organization)} to the live catalog?`,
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
    `${ui.INDENT}Run ${ui.command('polar config migrations')} to list the latest migrations and check their progress.`,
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
        ui.success(
          `Migration started for ${target(organization)}, it runs in the background`,
        ),
        ...checkOn(),
        ui.blank,
      ]
}

interface Flags {
  readonly org: Option.Option<string>
  readonly confirmed: boolean
  readonly customers: ReadonlyArray<string>
}

export const migrate = Command.make('migrate', {
  org,
  confirmed,
  customers,
}).pipe(
  Command.withDescription(
    'Move customers on older catalog versions to the live one. Each subscription switches to the live version of its product at its next renewal, without an email to the customer, and credits outside a subscription move right away. Canceling subscriptions and those with a pending change stay as they are. The migration keeps going after you close the terminal: run polar config migrations to check progress',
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
  ]),
  output({
    result: MigrateOutput,
    run: ({ org, confirmed, customers }: Flags, { say }: Say) =>
      Effect.gen(function* () {
        const billing = yield* BillingConfig
        const { json } = yield* Output
        const organization = yield* (yield* Organizations).resolve(
          Option.getOrUndefined(org),
        )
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
      render(result.organization, result.preview, result.migration),
    telemetry: (result) => ({
      config_status: result.migration?.status ?? 'previewed',
    }),
  }),
)
