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
import { useInViewport } from '@/hooks/utils'
import { schemas } from '@polar-sh/client'
import { Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight, ShortText } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode, useEffect, useState } from 'react'
import { getEventsExplorerHref } from './meterDefinition'
import { MeterSectionHeader } from './MeterSectionHeader'

const PREVIEW_SIZE = 10
const PAGE_SIZE = 50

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
        <Text color="muted" truncate>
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
            <Text monospace truncate>
              {event.external_customer_id ?? '—'}
            </Text>
          )}
        </DetailRow>
        <DetailRow label="Event ID" copyValue={event.id}>
          <Text monospace truncate>
            {event.id}
          </Text>
        </DetailRow>
        {metadata.map(([key, value]) => (
          <DetailRow
            key={key}
            label={formatKey(key)}
            copyValue={formatValue(value)}
          >
            <Text monospace truncate>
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
              <Text color="muted" monospace truncate>
                {event.external_customer_id ?? '—'}
              </Text>
            ),
        } satisfies CondensedTableColumn<schemas['Event']>,
      ]
    : []),
]

// The latest events the meter counted. A row opens in place to show them.
export const MeterRecentEvents = ({
  organization,
  meter,
  customerId,
  preview = false,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
  // Only this customer's events, without a column to say whose they are.
  customerId?: string
  // The latest few, with a way to the rest, in place of all.
  preview?: boolean
}) => {
  const { data, isLoading, hasNextPage, fetchNextPage, isFetchingNextPage } =
    useInfiniteEvents(organization.id, {
      meter_id: meter.id,
      limit: preview ? PREVIEW_SIZE : PAGE_SIZE,
      ...(customerId ? { customer_id: customerId } : {}),
    })
  const events = [
    ...new Map(
      (data?.pages ?? [])
        .flatMap((page) => page.items)
        .map((event) => [event.id, event]),
    ).values(),
  ]
  const table = useCondensedTable({
    columns: columns(organization, !customerId),
    rows: events,
    getRowId: (event) => event.id,
  })
  const [expanded, setExpanded] = useState<string | null>(null)
  const { ref: endRef, inViewport: isEndVisible } =
    useInViewport<HTMLDivElement>()
  useEffect(() => {
    if (!preview && isEndVisible && hasNextPage && !isFetchingNextPage) {
      fetchNextPage()
    }
  }, [preview, isEndVisible, hasNextPage, isFetchingNextPage, fetchNextPage])

  return (
    <Box flexDirection="column" rowGap="m">
      <MeterSectionHeader
        title={preview ? 'Recent events' : customerId ? 'Events' : undefined}
        viewAll={
          preview && hasNextPage
            ? {
                href: `/dashboard/${organization.slug}/products/meters/${meter.id}/events`,
                label: 'View all',
              }
            : undefined
        }
        aside={
          <Link
            href={getEventsExplorerHref(
              organization.slug,
              meter.filter,
              customerId,
            )}
            className="flex items-center gap-1"
          >
            <Text color="muted">Event explorer</Text>
            <Box color="text-secondary">
              <ArrowUpRight className="size-3.5" />
            </Box>
          </Link>
        }
      />
      <Box flexDirection="column">
        {(isLoading || events.length > 0) && (
          <CondensedTableHeader table={table} inset="m" expandable />
        )}
        {isLoading ? (
          <CondensedTableSkeleton table={table} inset="m" expandable />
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
      {!preview && hasNextPage && (
        <div ref={endRef}>
          <Box justifyContent="center" paddingVertical="l">
            {isFetchingNextPage && <Spinner />}
          </Box>
        </div>
      )}
    </Box>
  )
}
