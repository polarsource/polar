import { Effect, Option } from 'effect'
import { Command, Flag } from 'effect/cli'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  type CatalogVersion,
  type Migration,
  type MigrationPreview,
  MigrationsOutput,
} from '@/schemas/BillingConfig'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import { plural } from '@/utils/billing-config/problems'
import { target } from '@/utils/billing-config/review'
import { output } from '@/utils/command'
import { org } from '@/utils/flags'
import { heading } from '@/utils/sections'
import * as ui from '@/utils/ui'

const limit = Flag.Int('limit').pipe(
  Flag.withDescription('How many of the latest migrations to list'),
  Flag.withDefault(10),
)

type Cell = readonly [plain: string, styled: string]

const cell = (text: string, style: (text: string) => string = String): Cell => [
  text,
  style(text),
]

const table = (rows: ReadonlyArray<ReadonlyArray<Cell>>) => {
  const widths = rows[0]!.map((_, index) =>
    Math.max(...rows.map((row) => Bun.stringWidth(row[index]![0]))),
  )
  return rows
    .map(
      (row) =>
        ui.INDENT +
        row
          .map(([plain, styled], index) =>
            index === row.length - 1
              ? styled
              : styled + ' '.repeat(widths[index]! - Bun.stringWidth(plain)),
          )
          .join('  '),
    )
    .join('\n')
}

// sv-SE formats local time as YYYY-MM-DD HH:MM:SS
const started = (migration: Migration) =>
  cell(new Date(migration.created_at).toLocaleString('sv-SE').slice(0, 16))

const version = (
  migration: Migration,
  catalogs: ReadonlyArray<CatalogVersion>,
): Cell => {
  const catalog = catalogs.find(({ id }) => id === migration.catalog_id)
  const name = catalog?.name ?? 'Untitled'
  const notes = [
    ...(catalog?.status === 'live' ? ['Current'] : []),
    ...(migration.customer_ids
      ? [`· ${plural(migration.customer_ids.length, 'customer')}`]
      : []),
  ].join(' ')
  return notes ? [`${name}  ${notes}`, `${name}  ${ui.dim(notes)}`] : cell(name)
}

const affects = (migration: Migration) => {
  const subscriptions =
    migration.switched_subscriptions_count +
    migration.pending_subscriptions_count
  const parts = [
    ...(subscriptions > 0 ? [plural(subscriptions, 'subscription')] : []),
    ...(migration.customers_count > 0
      ? [
          `${plural(migration.customers_count, "customer's", "customers'")} credits`,
        ]
      : []),
  ]
  return parts.length > 0 ? cell(parts.join(', ')) : cell('Nothing', ui.dim)
}

// Follows the subscription switches, not the job that scheduled them
const status = (migration: Migration) => {
  if (migration.status === 'running') return cell('Scheduling', ui.yellow)
  const switched = migration.switched_subscriptions_count
  const pending = migration.pending_subscriptions_count
  if (pending === 0) return cell('Completed', ui.green)
  return cell(`${switched} of ${switched + pending} switched`, ui.yellow)
}

const outdatedRows = (outdated: MigrationPreview | null) => {
  if (outdated === null) return []
  const rows: Array<readonly [string, string]> = []
  if (outdated.subscriptions_count > 0) {
    rows.push(['Subscriptions', String(outdated.subscriptions_count)])
  }
  if (outdated.customers_count > 0) {
    rows.push(['Credits', plural(outdated.customers_count, 'customer')])
  }
  return rows
}

const render = ({
  organization,
  migrations,
  outdated,
  catalogs,
}: {
  readonly organization: ActiveOrganization
  readonly migrations: ReadonlyArray<Migration>
  readonly outdated: MigrationPreview | null
  readonly catalogs: ReadonlyArray<CatalogVersion>
}) => {
  const rows = outdatedRows(outdated)
  return [
    ...(rows.length > 0
      ? [ui.blank, heading('Still on older versions'), ui.keyValue(rows)]
      : []),
    ui.blank,
    ...(migrations.length === 0
      ? [ui.step(`No migrations for ${target(organization)} yet`)]
      : [
          heading('Migrations'),
          table([
            ['Started', 'Version', 'Affects', 'Status'].map((title) =>
              cell(title, ui.dim),
            ),
            ...migrations.map((migration) => [
              started(migration),
              version(migration, catalogs),
              affects(migration),
              status(migration),
            ]),
          ]),
        ]),
    ui.blank,
  ]
}

export const migrations = Command.make('migrations', { org, limit }).pipe(
  Command.withDescription(
    'List the latest migrations: the version each moved customers to, what it affects, and how many of its subscriptions have switched. A migration schedules each subscription to switch at its next renewal, so it shows how many have switched until all have. Also counts what is still on older versions',
  ),
  Command.withExamples([
    {
      command: 'polar config migrations',
      description: 'Check the progress of the latest migrations',
    },
  ]),
  output({
    result: MigrationsOutput,
    run: ({
      org,
      limit,
    }: {
      readonly org: Option.Option<string>
      readonly limit: number
    }) =>
      Effect.gen(function* () {
        const organization = yield* (yield* Organizations).resolve(
          Option.getOrUndefined(org),
        )
        return {
          organization,
          ...(yield* (yield* BillingConfig).migrations(organization, limit)),
        }
      }),
    render,
  }),
)
