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
import { migrateHint } from '@/utils/billing-config/review'
import { output } from '@/utils/command'
import { org } from '@/utils/flags'
import { section } from '@/utils/sections'
import * as ui from '@/utils/ui'

const limit = Flag.Int('limit').pipe(
  Flag.withDescription('How many of the latest migrations to list'),
  Flag.withDefault(10),
  Flag.filter(
    (value) => value >= 1,
    () => 'Expected a number of 1 or more',
  ),
)

interface Cell {
  readonly text: string
  readonly style: (text: string) => string
}

const cell = (text: string, style: Cell['style'] = String): Cell => ({
  text,
  style,
})

const table = (rows: ReadonlyArray<ReadonlyArray<Cell>>) => {
  const widths = rows[0]!.map((_, index) =>
    Math.max(...rows.map((row) => Bun.stringWidth(row[index]!.text))),
  )
  return rows
    .map(
      (row) =>
        ui.INDENT +
        row
          .map(({ text, style }, index) =>
            style(
              index === row.length - 1 ? text : ui.pad(text, widths[index]!),
            ),
          )
          .join('  '),
    )
    .join('\n')
}

// sv-SE formats local dates as YYYY-MM-DD
const started = (migration: Migration) =>
  cell(new Date(migration.created_at).toLocaleDateString('sv-SE'))

const STALLED_AFTER_MS = 10 * 60 * 1000
const VERSION_WIDTH = 24

const stalled = (migration: Migration) =>
  migration.status === 'running' &&
  Date.now() - Date.parse(migration.modified_at ?? migration.created_at) >
    STALLED_AFTER_MS

// Follows the subscription switches, not the job that scheduled them
const glyph = (migration: Migration) => {
  if (stalled(migration)) return cell('▲', ui.yellow)
  if (migration.status === 'running') return cell('●', ui.yellow)
  if (migration.pending_subscriptions_count > 0) return cell('◐', ui.dim)
  return cell('✔', ui.green)
}

const version = (
  migration: Migration,
  catalogs: ReadonlyArray<CatalogVersion>,
) =>
  cell(
    ui.truncate(
      catalogs.find(({ id }) => id === migration.catalog_id)?.name ??
        'Untitled',
      VERSION_WIDTH,
    ),
  )

const progress = (migration: Migration) => {
  if (stalled(migration)) {
    return cell(`${migration.subscriptions_count} so far, stalled`, ui.yellow)
  }
  if (migration.status === 'running') {
    return cell(`${migration.subscriptions_count} so far`)
  }
  const total =
    migration.switched_subscriptions_count +
    migration.pending_subscriptions_count
  if (total > 0) {
    return cell(
      `${migration.switched_subscriptions_count} of ${total} switched`,
    )
  }
  return migration.customers_count > 0
    ? cell('No subscriptions', ui.dim)
    : cell('Nothing moved', ui.dim)
}

const notes = (migration: Migration) =>
  cell(
    [
      ...(migration.customers_count > 0
        ? [`credits of ${plural(migration.customers_count, 'customer')}`]
        : []),
      ...(migration.customer_ids
        ? [`${plural(migration.customer_ids.length, 'customer')} only`]
        : []),
    ].join(', '),
    ui.dim,
  )

const outdatedValue = (outdated: MigrationPreview | null) => {
  if (outdated === null) return null
  const parts = [
    ...(outdated.subscriptions_count > 0
      ? [plural(outdated.subscriptions_count, 'subscription')]
      : []),
    ...(outdated.customers_count > 0
      ? [`credits of ${plural(outdated.customers_count, 'customer')}`]
      : []),
  ]
  return parts.length > 0 ? parts.join(', ') : null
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
  const stillOutdated = outdatedValue(outdated)
  return [
    ...section(
      'Summary',
      ui.keyValue([
        ['Organization', organization.name],
        ['Environment', organization.environment],
        ...(stillOutdated
          ? [['On older versions', stillOutdated] as const]
          : []),
      ]),
    ),
    ...section(
      'Migrations',
      migrations.length === 0
        ? ui.step('No migrations yet')
        : table([
            ['', 'Started', 'Version', 'Progress', 'Notes'].map((title) =>
              cell(title, ui.dim),
            ),
            ...migrations.map((migration) => [
              glyph(migration),
              started(migration),
              version(migration, catalogs),
              progress(migration),
              notes(migration),
            ]),
          ]),
    ),
    ...migrateHint(outdated),
    ui.blank,
  ]
}

export const migrations = Command.make('migrations', { org, limit }).pipe(
  Command.withDescription(
    'List the latest migrations and how far each has got. A migration schedules each subscription to switch to the live version at its next renewal, so progress counts the subscriptions that have switched so far. The summary shows what is still on older versions',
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
