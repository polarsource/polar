'use client'

import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { formatDay, formatTimeOfDay } from '@/components/Events/timestampFormat'
import {
  CondensedTable,
  CondensedTableCell,
  CondensedTableExpanderCell,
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
import { useState, type ReactNode } from 'react'

type Migration = schemas['CatalogMigration']

const LABEL_COLUMN = { width: 172 }

const plural = (count: number, one: string, many: string) =>
  `${count.toLocaleString()} ${count === 1 ? one : many}`

const scope = ({ customer_ids }: Migration) =>
  customer_ids === null
    ? 'All customers'
    : plural(customer_ids.length, 'customer', 'customers')

const minutesTaken = ({ created_at, completed_at }: Migration) =>
  completed_at
    ? Math.max(
        1,
        Math.round(
          (new Date(completed_at).getTime() - new Date(created_at).getTime()) /
            60_000,
        ),
      )
    : null

const Version = ({
  organization,
  catalogId,
}: {
  organization: schemas['Organization']
  catalogId: string
}) => {
  const { data: labels } = useCatalogVersionLabels(organization)
  const catalog = labels?.get(catalogId)
  return (
    <Box alignItems="center" columnGap="s" minWidth={0}>
      <Text lineClamp={1}>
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
          <Text color="text-secondary">Current</Text>
        </Box>
      ) : null}
    </Box>
  )
}

const MigrationStatus = ({ migration }: { migration: Migration }) =>
  migration.status === 'running' ? (
    <StatusLabel
      shape="half"
      tone="blue"
      label="Running"
      description="Customers are being moved now."
    />
  ) : (
    <StatusLabel
      shape="check"
      tone="green"
      muted
      label="Completed"
      description="Every subscription and meter balance was handled."
    />
  )

const DetailLine = ({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) => (
  <Box alignItems="baseline" gap="l" paddingHorizontal="m" paddingVertical="xs">
    <CondensedTableExpanderCell />
    <CondensedTableCell column={LABEL_COLUMN}>
      <Text color="text-secondary">{label}</Text>
    </CondensedTableCell>
    <CondensedTableCell>{children}</CondensedTableCell>
  </Box>
)

// Worded like the review in polar config migrate, in the past tense.
const Details = ({ migration }: { migration: Migration }) => {
  const minutes = minutesTaken(migration)
  return (
    <Box flexDirection="column" paddingBottom="s">
      {migration.subscriptions_count ? (
        <DetailLine label="Next renewal">
          <Text fontVariantNumeric="tabular-nums">
            {plural(
              migration.subscriptions_count,
              'subscription',
              'subscriptions',
            )}{' '}
            {migration.subscriptions_count === 1 ? 'was' : 'were'} set to switch
            on {migration.subscriptions_count === 1 ? 'its' : 'their'} next
            cycle
          </Text>
        </DetailLine>
      ) : null}
      {migration.customers_count ? (
        <DetailLine label="Immediately">
          <Text fontVariantNumeric="tabular-nums">
            {plural(migration.customers_count, 'customer', 'customers')} with a
            meter balance not tied to a subscription moved
          </Text>
        </DetailLine>
      ) : null}
      <DetailLine label="Finished">
        {migration.completed_at && minutes !== null ? (
          <Box alignItems="baseline" columnGap="s">
            <Text fontVariantNumeric="tabular-nums">
              {formatDay(new Date(migration.completed_at))}
            </Text>
            <Text color="text-secondary" fontVariantNumeric="tabular-nums">
              {formatTimeOfDay(new Date(migration.completed_at))} after{' '}
              {plural(minutes, 'minute', 'minutes')}
            </Text>
          </Box>
        ) : (
          <Text color="text-secondary">Still running</Text>
        )}
      </DetailLine>
    </Box>
  )
}

const columns = (
  organization: schemas['Organization'],
): CondensedTableColumn<Migration>[] => [
  {
    id: 'created_at',
    header: 'Started',
    meta: { width: 172 },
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
    header: 'Moved to',
    meta: { grow: 2, minWidth: 120 },
    cell: ({ row }) => (
      <Version
        organization={organization}
        catalogId={row.original.catalog_id}
      />
    ),
  },
  {
    id: 'customers',
    header: 'Customers',
    meta: { grow: 1, minWidth: 112 },
    cell: ({ row }) => (
      <Text
        color={row.original.customer_ids ? 'text-primary' : 'text-secondary'}
        lineClamp={1}
      >
        {scope(row.original)}
      </Text>
    ),
  },
  {
    id: 'status',
    header: 'Status',
    meta: { width: 120 },
    cell: ({ row }) => <MigrationStatus migration={row.original} />,
  },
]

const CompactRow = ({
  organization,
  migration,
}: {
  organization: schemas['Organization']
  migration: Migration
}) => (
  <>
    <Box alignItems="center" justifyContent="between" gap="m">
      <Version organization={organization} catalogId={migration.catalog_id} />
      <Box flexShrink={0}>
        <MigrationStatus migration={migration} />
      </Box>
    </Box>
    <Text fontSize={1} lineHeight="snug" color="text-secondary" lineClamp={1}>
      {scope(migration)} ·{' '}
      <FormattedDateTime datetime={migration.created_at} resolution="time" />
    </Text>
  </>
)

// Each migration of the organization's customers, newest first. The newest
// is open, so the page says what the last one did.
export const MigrationsTable = ({
  organization,
  migrations,
}: {
  organization: schemas['Organization']
  migrations: Migration[]
}) => {
  const [toggled, setToggled] = useState<Record<string, boolean>>({})
  const isExpanded = (migration: Migration) =>
    toggled[migration.id] ?? migration.id === migrations[0]?.id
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
          render: (migration) => <Details migration={migration} />,
        }}
      />
    </Box>
  )
}
