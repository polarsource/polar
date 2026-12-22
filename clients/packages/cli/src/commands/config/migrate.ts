import { Effect, Option } from 'effect'
import { Command, Flag, Prompt } from 'effect/cli'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  BillingConfigError,
  type DateRange,
  MigrateOutput,
  type Migration,
  type MigrationReview,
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
const credits = (count: number) => `credits of ${plural(count, 'customer')}`

// sv-SE formats local dates as YYYY-MM-DD
const day = (date: string) => new Date(date).toLocaleDateString('sv-SE')

const span = ({ first, last }: DateRange) =>
  day(first) === day(last) ? day(first) : `${day(first)} to ${day(last)}`

const versionName = ({ version }: MigrationReview) => version ?? 'Untitled'

type Row = readonly [string, string]

const migratingRows = ({ preview, items }: MigrationReview): Row[] => {
  if (items.length === 0) {
    return [
      ...(preview.subscriptions_count > 0
        ? [
            [
              'Next renewal',
              subscriptions(preview.subscriptions_count),
            ] as const,
          ]
        : []),
      ...(preview.customers_count > 0
        ? [['Credits', credits(preview.customers_count)] as const]
        : []),
    ]
  }
  return items.flatMap((item): Row[] => {
    if (item.resource === 'product') {
      return item.subscriptions_count > 0
        ? [[item.name, subscriptions(item.subscriptions_count)]]
        : []
    }
    return item.customers_count > 0
      ? [[item.name, credits(item.customers_count)]]
      : []
  })
}

const effectRows = ({ preview, takes_effect }: MigrationReview): Row[] => {
  if (!takes_effect || preview.subscriptions_count === 0) return []
  const when = preview.subscriptions_count === 1 ? 'its' : 'each'
  return [['Takes effect', `${span(takes_effect)}, at ${when} renewal`]]
}

const cancelingRow = ({ preview, canceling_ends }: MigrationReview): Row[] => {
  const count = preview.canceling_subscriptions_count
  if (count === 0) return []
  if (!canceling_ends) return [['Canceling', subscriptions(count)]]
  const verb = count === 1 ? 'ends' : 'end'
  return [
    ['Canceling', `${subscriptions(count)}, ${verb} ${span(canceling_ends)}`],
  ]
}

const notMigratingRows = (review: MigrationReview): Row[] => [
  ...cancelingRow(review),
  ...(
    [
      ['Scheduled changes', review.preview.changing_subscriptions_count],
      ['Past due', review.preview.past_due_subscriptions_count],
      ['Paused', review.preview.paused_subscriptions_count],
    ] as const
  ).flatMap(([label, count]): Row[] =>
    count > 0 ? [[label, subscriptions(count)]] : [],
  ),
]

const changes = (review: MigrationReview) => {
  const migrating = migratingRows(review)
  const effect = effectRows(review)
  const notMigrating = notMigratingRows(review)
  const lines = ui
    .keyValue([...migrating, ...effect, ...notMigrating])
    .split('\n')
  const take = (count: number) => lines.splice(0, count)
  const groups: string[][] = []
  if (migrating.length > 0) {
    const group = [heading('Migrating'), ...take(migrating.length)]
    if (effect.length > 0) group.push(ui.blank, ...take(effect.length))
    groups.push(group)
  }
  if (notMigrating.length > 0) {
    groups.push([heading('Not migrating'), ...take(notMigrating.length)])
  }
  return groups.flatMap((group, index) =>
    index === 0 ? group : [ui.blank, ...group],
  )
}

const summary = (organization: ActiveOrganization, review: MigrationReview) => {
  const lines = changes(review)
  return [
    ...section(
      'Summary',
      ui.keyValue([
        ['Organization', organization.name],
        ['Environment', organization.environment],
        ['Moving to', versionName(review)],
      ]),
    ),
    ...(lines.length > 0
      ? section('Review the changes', lines.join('\n'))
      : []),
    ...(review.preview.subscriptions_count > 0
      ? [
          ui.blank,
          ui.warning(
            "Customers aren't emailed, so let them know first if their price changes.",
          ),
        ]
      : []),
  ]
}

const empty = ({ preview }: MigrationReview) =>
  preview.subscriptions_count === 0 && preview.customers_count === 0

const approve = (
  organization: ActiveOrganization,
  review: MigrationReview,
  json: boolean,
  confirmed: boolean,
  say: Say['say'],
) =>
  Effect.gen(function* () {
    if (confirmed) return
    if (json || !(yield* interactive)) {
      return yield* new BillingConfigError({
        message: `Confirmation needed to migrate ${target(organization)}`,
        hint: 'Pass --confirm to migrate without asking.',
      })
    }
    yield* say([ui.blank])
    const accepted = yield* Prompt.run(
      Prompt.Confirm({
        message: `Queue the migration to ${versionName(review)}?`,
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
  review: MigrationReview,
  migration: Migration | null,
) => {
  if (migration === null) {
    return empty(review)
      ? [
          ui.blank,
          ui.success(`Nothing to migrate for ${target(organization)}`),
          ui.blank,
        ]
      : []
  }
  return [
    ui.blank,
    ui.success(`Queued the migration to ${versionName(review)}`),
    ...next(
      `${ui.INDENT}Run ${ui.command('polar config migrations')} to check its progress.`,
    ),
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
    'Move customers on older catalog versions to the live one. Each subscription switches to the live version of its product at its next renewal, without an email to the customer, and credits outside a subscription move right away. Subscriptions that are canceling, past due or paused, and those with a pending change, stay as they are. The migration is queued and runs in the background: run polar config migrations to check its progress',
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
        const review = yield* billing.reviewMigration(organization, customers)
        yield* say(summary(organization, review))
        if (empty(review)) {
          return { organization, ...review, migration: null }
        }
        yield* approve(organization, review, json, confirmed, say)
        const migration = yield* billing.migrate(organization, customers)
        return { organization, ...review, migration }
      }),
    render: ({ organization, migration, ...review }) =>
      render(organization, review, migration),
    telemetry: (result) => ({
      config_status: result.migration?.status ?? 'previewed',
    }),
  }),
)
