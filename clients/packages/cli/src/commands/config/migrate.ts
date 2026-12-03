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
import { target } from '@/utils/billing-config/review'
import { type Say, output } from '@/utils/command'
import { confirm as confirmed, org } from '@/utils/flags'
import { Output } from '@/utils/output'
import { withProgress } from '@/utils/progress'
import { interactive } from '@/utils/prompt'
import { section } from '@/utils/sections'
import * as ui from '@/utils/ui'

const customers = Flag.String('customer').pipe(
  Flag.withDescription(
    'Only migrate the customer with this ID, to try it on one first. Repeatable',
  ),
  Flag.atLeast(0),
)

const dryRun = Flag.Boolean('dry-run').pipe(
  Flag.withDefault(false),
  Flag.withDescription('Show what would move, without migrating'),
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
      'ending at renewal',
    ),
    ...nonZero(
      preview.changing_subscriptions_count,
      'Changing',
      'keeping their scheduled change',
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
          'Subscriptions',
          `${preview.subscriptions_count}, at their next renewal`,
        ],
        [
          'Unused credits',
          `${plural(preview.customers_count, 'customer')}, right away`,
        ],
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
        hint: 'Pass --confirm to migrate without asking, or --dry-run to only look.',
      })
    }
    const accepted = yield* Prompt.run(
      Prompt.Confirm({
        message:
          preview.subscriptions_count > 0
            ? `Move ${subscriptions(preview.subscriptions_count)} of ${target(organization)} to the live catalog?`
            : `Move unused credits of ${target(organization)} to the live catalog?`,
        initial: false,
      }),
    ).pipe(Effect.orElseSucceed(() => false))
    if (!accepted) {
      return yield* new BillingConfigError({
        message: 'Migration cancelled, nothing changed',
      })
    }
  })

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
  return [
    ...section(
      'Migrated',
      ui.keyValue([
        [
          'Subscriptions',
          `${migration.subscriptions_count}, at their next renewal`,
        ],
        [
          'Unused credits',
          `${plural(migration.customers_count, 'customer')}, moved now`,
        ],
      ]),
    ),
    ui.blank,
    migration.status === 'completed'
      ? ui.success(`Migrated ${target(organization)} to the live catalog`)
      : ui.warning(`Still migrating ${target(organization)}`),
    ui.blank,
  ]
}

interface Flags {
  readonly org: Option.Option<string>
  readonly confirmed: boolean
  readonly customers: ReadonlyArray<string>
  readonly dryRun: boolean
}

export const migrate = Command.make('migrate', {
  org,
  confirmed,
  customers,
  dryRun,
}).pipe(
  Command.withDescription(
    'Move customers on older catalog versions to the live one. Each subscription switches to the live version of its product at its next renewal, without an email to the customer, and unused credits move to the live meters. Canceling subscriptions and those with a pending change stay as they are',
  ),
  Command.withExamples([
    {
      command: 'polar config migrate',
      description: 'Show what would move, then migrate after confirmation',
    },
    {
      command: 'polar config migrate --dry-run',
      description: 'Only show what would move',
    },
    {
      command: 'polar config migrate --customer <id> --confirm',
      description: 'Migrate a single customer without asking',
    },
  ]),
  output({
    result: MigrateOutput,
    run: ({ org, confirmed, customers, dryRun }: Flags, { say }: Say) =>
      Effect.gen(function* () {
        const billing = yield* BillingConfig
        const { json } = yield* Output
        const organization = yield* (yield* Organizations).resolve(
          Option.getOrUndefined(org),
        )
        const preview = yield* billing.previewMigration(organization, customers)
        yield* say(summary(organization, preview))
        if (dryRun || empty(preview)) {
          return { organization, preview, migration: null }
        }
        yield* approve(organization, preview, json, confirmed)
        const migration = yield* withProgress((progress) =>
          Effect.gen(function* () {
            yield* progress.start('Migrating')
            return yield* billing.migrate(organization, customers)
          }),
        )
        return { organization, preview, migration }
      }),
    render: ({ organization, preview, migration }) =>
      render(organization, preview, migration),
    telemetry: ({ migration }) => ({
      config_status: migration?.status ?? 'previewed',
    }),
  }),
)
