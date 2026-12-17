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

const STALLED_AFTER_MS = 10 * 60 * 1000

const version = (
  migration: Migration,
  catalogs: ReadonlyArray<CatalogVersion>,
) =>
  cell(
    catalogs.find(({ id }) => id === migration.catalog_id)?.name ?? 'Untitled',
  )

const stalled = (migration: Migration) =>
  Date.now() - Date.parse(migration.modified_at ?? migration.created_at) >
  STALLED_AFTER_MS

// Follows the subscription switches, not the job that scheduled them
const status = (migration: Migration) => {
  if (migration.status === 'running') {
    return stalled(migration) ? cell('stalled', ui.red) : cell('scheduling')
  }
  if (migration.pending_subscriptions_count > 0) return cell('at renewal')
  return cell('done', ui.green)
}

const switched = (migration: Migration) => {
  if (migration.status === 'running') {
    return cell(`${migration.subscriptions_count} so far`)
  }
  const total =
    migration.switched_subscriptions_count +
    migration.pending_subscriptions_count
  return total > 0
    ? cell(`${migration.switched_subscriptions_count} / ${total}`)
    : cell('—', ui.dim)
}

const credits = (migration: Migration) =>
  migration.customers_count > 0
    ? cell(plural(migration.customers_count, 'customer'))
    : cell('—', ui.dim)

const scope = (migration: Migration) =>
  migration.customer_ids
    ? cell(plural(migration.customer_ids.length, 'customer'))
    : cell('all')

const outdatedRows = (outdated: MigrationPreview | null) => {
  if (outdated === null) return []
  const rows: Array<readonly [string, string]> = []
  if (outdated.subscriptions_count > 0) {
    rows.push([
      'Subscriptions',
      `${outdated.subscriptions_count} on older versions`,
    ])
  }
  if (outdated.customers_count > 0) {
    rows.push(['Credits', plural(outdated.customers_count, 'customer')])
  }
  return rows
}

const title = (text: string) => `${ui.INDENT}${ui.dim(text.toUpperCase())}`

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
      ? [ui.blank, title('Outdated'), ui.keyValue(rows)]
      : []),
    ui.blank,
    ...(migrations.length === 0
      ? [ui.step(`No migrations for ${target(organization)} yet`)]
      : [
          title('Migrations'),
          table([
            ['', 'To', 'Status', 'Switched', 'Credits', 'Scope'].map((text) =>
              cell(text, ui.dim),
            ),
            ...migrations.map((migration) => [
              started(migration),
              version(migration, catalogs),
              status(migration),
              switched(migration),
              credits(migration),
              scope(migration),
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
