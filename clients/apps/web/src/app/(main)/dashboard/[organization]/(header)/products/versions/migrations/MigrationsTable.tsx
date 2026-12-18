'use client'

import { EventTimestamp } from '@/components/Events/EventTimestamp'
import {
  CondensedTable,
  CondensedTableHeader,
  useCondensedTable,
  type CondensedTableColumn,
} from '@/components/Shared/CondensedTable'
import { StatusLabel } from '@/components/Shared/StatusIcon'
import { useCatalogVersionLabels } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import Link from 'next/link'
import { useState } from 'react'
import {
  MigrationSubscriptions,
  STARTED_WIDTH,
  STATUS_WIDTH,
} from './MigrationSubscriptions'

type Migration = schemas['CatalogMigration']

const LABEL_COLUMN = { width: STARTED_WIDTH }

const plural = (count: number, one: string, many: string) =>
  `${count.toLocaleString()} ${count === 1 ? one : many}`

const affects = (migration: Migration) => {
  const subscriptions =
    migration.switched_subscriptions_count +
    migration.pending_subscriptions_count
  const credits = migration.customers_count
  return {
    subscriptions: subscriptions
      ? plural(subscriptions, 'subscription', 'subscriptions')
      : null,
    credits: credits
      ? `Balances for ${plural(credits, 'customer', 'customers')}`
      : null,
  }
}

const Affects = ({ migration }: { migration: Migration }) => {
  const { subscriptions, credits } = affects(migration)
  if (!subscriptions && !credits) return <Text color="muted">Nothing</Text>
  return (
    <Box alignItems="center" columnGap="s" minWidth={0}>
      {subscriptions ? (
        <Box flexShrink={0}>
          <Text tabularNums>{subscriptions}</Text>
        </Box>
      ) : null}
      {credits ? (
        <Text color="muted" tabularNums truncate>
          {credits}
        </Text>
      ) : null}
    </Box>
  )
}

const Version = ({
  organization,
  catalogId,
  customerIds,
}: {
  organization: schemas['Organization']
  catalogId: string
  customerIds: string[] | null
}) => {
  const { data: labels } = useCatalogVersionLabels(organization)
  const catalog = labels?.get(catalogId)
  return (
    <Box alignItems="center" columnGap="s" minWidth={0}>
      <Text truncate>
        <Link
          href={`/dashboard/${organization.slug}/products/versions/${catalogId}`}
          onClick={(event) => event.stopPropagation()}
          className="hover:underline hover:decoration-current/30 hover:underline-offset-4"
        >
          {labels ? (catalog?.name ?? 'Untitled') : '…'}
        </Link>
      </Text>
      {catalog?.status === 'live' ? (
        <Box flexShrink={0}>
          <Text color="muted">Current</Text>
        </Box>
      ) : null}
      {customerIds ? (
        <Box flexShrink={0}>
          <Text color="muted">
            · {plural(customerIds.length, 'customer', 'customers')}
          </Text>
        </Box>
      ) : null}
    </Box>
  )
}

const progressShape = (switched: number, total: number) => {
  const share = switched / total
  return share < 1 / 3 ? 'empty' : share < 2 / 3 ? 'half' : 'most'
}

// Follows the subscription switches, not the job that scheduled them.
const MigrationStatus = ({ migration }: { migration: Migration }) => {
  if (migration.status === 'running') {
    return (
      <StatusLabel
        shape="half"
        tone="blue"
        label="Scheduling"
        description="Subscriptions are being scheduled to switch now."
      />
    )
  }
  const switched = migration.switched_subscriptions_count
  const pending = migration.pending_subscriptions_count
  if (pending === 0) {
    return (
      <StatusLabel
        shape="check"
        tone="green"
        muted
        label="Completed"
        description="Every subscription it scheduled has switched."
      />
    )
  }
  const total = switched + pending
  return (
    <StatusLabel
      shape={progressShape(switched, total)}
      tone="blue"
      label={`${switched.toLocaleString()} of ${total.toLocaleString()} switched`}
      description={`${plural(pending, 'subscription switches', 'subscriptions switch')} at their next renewal.`}
    />
  )
}

const columns = (
  organization: schemas['Organization'],
): CondensedTableColumn<Migration>[] => [
  {
    id: 'created_at',
    header: 'Started',
    meta: LABEL_COLUMN,
    cell: ({ row }) => (
      <EventTimestamp
        timestamp={row.original.created_at}
        format="datetime"
        focusable={false}
      />
    ),
  },
  {
    id: 'version',
    header: 'Version',
    meta: { grow: 2, minWidth: 120 },
    cell: ({ row }) => (
      <Version
        organization={organization}
        catalogId={row.original.catalog_id}
        customerIds={row.original.customer_ids}
      />
    ),
  },
  {
    id: 'affects',
    header: 'Affects',
    meta: { grow: 1, minWidth: 112 },
    cell: ({ row }) => <Affects migration={row.original} />,
  },
  {
    id: 'status',
    header: 'Status',
    meta: { width: STATUS_WIDTH },
    cell: ({ row }) => <MigrationStatus migration={row.original} />,
  },
]

const CompactRow = ({
  organization,
  migration,
}: {
  organization: schemas['Organization']
  migration: Migration
}) => {
  const { subscriptions, credits } = affects(migration)
  return (
    <>
      <Box alignItems="center" justifyContent="between" gap="m">
        <Version
          organization={organization}
          catalogId={migration.catalog_id}
          customerIds={migration.customer_ids}
        />
        <Box flexShrink={0}>
          <MigrationStatus migration={migration} />
        </Box>
      </Box>
      <Text variant="caption" color="muted" truncate>
        {[subscriptions, credits].filter(Boolean).join(' · ') || 'Nothing'} ·{' '}
        <FormattedDateTime datetime={migration.created_at} resolution="time" />
      </Text>
    </>
  )
}

export const MigrationsTable = ({
  organization,
  migrations,
  linkedMigrationId,
}: {
  organization: schemas['Organization']
  migrations: Migration[]
  linkedMigrationId?: string
}) => {
  const [toggled, setToggled] = useState<Record<string, boolean>>({})
  const isExpanded = (migration: Migration) =>
    toggled[migration.id] ??
    migration.id === (linkedMigrationId ?? migrations[0]?.id)
  const table = useCondensedTable({
    columns: columns(organization),
    rows: migrations,
    getRowId: (migration) => migration.id,
  })
  return (
    <Box flexDirection="column">
      <CondensedTableHeader table={table} compact expandable />
      <CondensedTable
        table={table}
        navigable={false}
        renderCompact={(migration) => (
          <CompactRow organization={organization} migration={migration} />
        )}
        expansion={{
          isExpanded,
          onToggle: (migration) =>
            setToggled((current) => ({
              ...current,
              [migration.id]: !isExpanded(migration),
            })),
          render: (migration) => (
            <MigrationSubscriptions
              organization={organization}
              migration={migration}
            />
          ),
        }}
      />
    </Box>
  )
}
