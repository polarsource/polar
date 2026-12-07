import { Effect, Option } from 'effect'
import { Command } from 'effect/cli'
import type { ActiveOrganization } from '@/schemas/Auth'
import { type Migration, MigrationsOutput } from '@/schemas/BillingConfig'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import { plural } from '@/utils/billing-config/problems'
import { target } from '@/utils/billing-config/review'
import { output } from '@/utils/command'
import { org } from '@/utils/flags'
import { heading } from '@/utils/sections'
import * as ui from '@/utils/ui'

// sv-SE formats local time as YYYY-MM-DD HH:MM:SS
const started = (migration: Migration) =>
  new Date(migration.created_at).toLocaleString('sv-SE').slice(0, 16)

const counted = ({ subscriptions_count, customers_count }: Migration) => {
  const subscriptions = plural(subscriptions_count, 'subscription')
  const credits = `credits of ${plural(customers_count, 'customer')}`
  if (customers_count === 0) return subscriptions
  if (subscriptions_count === 0) return credits
  return `${subscriptions}, ${credits}`
}

const moved = (migration: Migration) => {
  const count = counted(migration)
  const only = migration.customer_ids
    ? ` (${plural(migration.customer_ids.length, 'customer')} only)`
    : ''
  return migration.status === 'completed'
    ? `${ui.green('done   ')}  ${count}${only}`
    : `${ui.yellow('running')}  ${count} so far${only}`
}

const render = (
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
        ui.blank,
        heading('Migrations'),
        ui.keyValue(
          migrations.map((migration) => [started(migration), moved(migration)]),
        ),
        ui.blank,
      ]

export const migrations = Command.make('migrations', { org }).pipe(
  Command.withDescription(
    'List the latest migrations, with how much each has moved so far and whether it is still running',
  ),
  Command.withExamples([
    {
      command: 'polar config migrations',
      description: 'Check the progress of the latest migrations',
    },
  ]),
  output({
    result: MigrationsOutput,
    run: ({ org }: { readonly org: Option.Option<string> }) =>
      Effect.gen(function* () {
        const organization = yield* (yield* Organizations).resolve(
          Option.getOrUndefined(org),
        )
        return {
          organization,
          migrations: yield* (yield* BillingConfig).migrations(organization),
        }
      }),
    render: (result) => render(result.organization, result.migrations),
  }),
)
