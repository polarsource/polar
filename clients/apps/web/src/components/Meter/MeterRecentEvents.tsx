'use client'

import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { CopyButton } from '@/components/Events/CopyButton'
import { EventEntityLink, formatKey } from '@/components/Events/EventEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import {
  CondensedTable,
  type CondensedTableColumn,
  CondensedTableEmpty,
  CondensedTableHeader,
  CondensedTableSkeleton,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import { useInfiniteEvents } from '@/hooks/queries/events'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight, ShortText } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode, useState } from 'react'
import { getEventsExplorerHref } from './meterDefinition'
import { MeterSectionHeader } from './MeterSectionHeader'

const LIMIT = 5

const formatValue = (value: unknown) =>
  typeof value === 'string' ? value : JSON.stringify(value)

// A label and value lined up with the row's time and event columns.
const DetailRow = ({
  label,
  copyValue,
  children,
}: {
  label: string
  copyValue?: string
  children: ReactNode
}) => (
  <div className="group">
    <Box alignItems="center" gap="l" minHeight={26}>
      <Box width={128} flexShrink={0}>
        <Text color="text-secondary" lineClamp={1}>
          {label}
        </Text>
      </Box>
      <Box minWidth={0} flexGrow={1}>
        {children}
      </Box>
      {copyValue && (
        <div className="opacity-0 group-focus-within:opacity-100 group-hover:opacity-100">
          <CopyButton value={copyValue} label={`Copy ${label.toLowerCase()}`} />
        </div>
      )}
    </Box>
  </div>
)

// What an event carried, under its row.
const EventDetails = ({
  organization,
  event,
}: {
  organization: schemas['Organization']
  event: schemas['Event']
}) => {
  const metadata = Object.entries(event.metadata ?? {})
  // Lined up with the row's first column: past its inset, the chevron and the
  // gap after it.
  return (
    <div className="pl-11">
      <Box flexDirection="column" paddingVertical="s">
        <DetailRow label="Time">
          <EventTimestamp timestamp={event.timestamp} format="datetime" />
        </DetailRow>
        <DetailRow label="Customer">
          {event.customer ? (
            <CustomerEntityLink
              organization={organization}
              customer={event.customer}
            />
          ) : (
            <Text fontFamily="mono" lineClamp={1}>
              {event.external_customer_id ?? '—'}
            </Text>
          )}
        </DetailRow>
        <DetailRow label="Event ID" copyValue={event.id}>
          <Text fontFamily="mono" lineClamp={1}>
            {event.id}
          </Text>
        </DetailRow>
        {metadata.map(([key, value]) => (
          <DetailRow
            key={key}
            label={formatKey(key)}
            copyValue={formatValue(value)}
          >
            <Text fontFamily="mono" lineClamp={1}>
              {formatValue(value)}
            </Text>
          </DetailRow>
        ))}
      </Box>
    </div>
  )
}

// The event log's columns, with the event and its customer as links.
const columns = (
  organization: schemas['Organization'],
  withCustomer: boolean,
): CondensedTableColumn<schemas['Event']>[] => [
  {
    id: 'time',
    header: 'Time',
    meta: { width: 128, skeleton: [104] },
    cell: ({ row: { original: event } }) => (
      <EventTimestamp
        timestamp={event.timestamp}
        format="precise"
        muted
        focusable={false}
      />
    ),
  },
  {
    id: 'event',
    header: 'Event',
    meta: { grow: 2, minWidth: 120, skeleton: [140, 180, 120] },
    cell: ({ row: { original: event } }) => (
      <EventEntityLink
        organization={organization}
        eventId={event.id}
        timestamp={new Date(event.timestamp)}
        event={event}
      />
    ),
  },
  ...(withCustomer
    ? [
        {
          id: 'customer',
          header: 'Customer',
          meta: { grow: 1, minWidth: 120, skeleton: [96, 120] },
          cell: ({
            row: { original: event },
          }: {
            row: { original: schemas['Event'] }
          }) =>
            event.customer ? (
              <CustomerEntityLink
                organization={organization}
                customer={event.customer}
              />
            ) : (
              <Text color="text-secondary" fontFamily="mono" lineClamp={1}>
                {event.external_customer_id ?? '—'}
              </Text>
            ),
        } satisfies CondensedTableColumn<schemas['Event']>,
      ]
    : []),
]

// The latest events the meter counted, with the way to all of them in the
// event explorer. A row opens in place to show the event.
export const MeterRecentEvents = ({
  organization,
  meter,
  customerId,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
  // Only this customer's events, without a column to say whose they are.
  customerId?: string
}) => {
  const { data, isLoading, isError } = useInfiniteEvents(organization.id, {
    meter_id: meter.id,
    limit: LIMIT,
    ...(customerId ? { customer_id: customerId } : {}),
  })
  const events = data?.pages[0]?.items ?? []
  const table = useCondensedTable({
    columns: columns(organization, !customerId),
    rows: events,
    getRowId: (event) => event.id,
  })
  const [expanded, setExpanded] = useState<string | null>(null)

  return (
    <Box flexDirection="column" rowGap="m">
      <MeterSectionHeader
        title="Recent events"
        aside={
          <Link
            href={getEventsExplorerHref(
              organization.slug,
              meter.id,
              customerId,
            )}
          >
            <Button variant="ghost" wrapperClassNames="gap-1.5">
              Meter events
              <ArrowUpRight className="size-4" />
            </Button>
          </Link>
        }
      />
      <Box flexDirection="column">
        {(isLoading || events.length > 0) && (
          <CondensedTableHeader table={table} inset="m" expandable />
        )}
        {isLoading ? (
          <CondensedTableSkeleton table={table} inset="m" expandable />
        ) : isError ? (
          <CondensedTableEmpty icon={ShortText} title="Events failed to load" />
        ) : events.length === 0 ? (
          <CondensedTableEmpty
            icon={ShortText}
            title="No events yet"
            description={
              customerId
                ? 'This customer hasn’t sent any events this meter counts.'
                : 'Events this meter counts show up as they arrive.'
            }
          />
        ) : (
          <CondensedTable
            table={table}
            inset="m"
            navigable={false}
            expansion={{
              isExpanded: (event) => event.id === expanded,
              onToggle: (event) =>
                setExpanded((id) => (id === event.id ? null : event.id)),
              render: (event) => (
                <EventDetails organization={organization} event={event} />
              ),
            }}
          />
        )}
      </Box>
    </Box>
  )
}
