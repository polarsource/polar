'use client'

import { getCustomerLabel } from '@/components/Customer/CustomerEntityLink'
import { EntityLink } from '@/components/Shared/EntityLink'
import { type EntityMenuAction } from '@/components/Shared/EntityLinkMenu'
import {
  EntityPreview,
  EntityPreviewSection,
  EntityPreviewTitle,
} from '@/components/Shared/EntityPreview'
import { useEvent } from '@/hooks/queries/events'
import { buildCustomerDashboardPath } from '@/utils/customer'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CircleUserRound } from '@polar-sh/orbit/icons'
import Link from 'next/link'

const MAX_METADATA = 4
const AROUND_MS = 60 * 60 * 1000

const explorerPath = (organization: schemas['Organization']) =>
  `/dashboard/${organization.slug}/analytics/events`

// The event explorer with the event open, over the hour either side of it so
// it is in the list too.
export const getEventHref = (
  organization: schemas['Organization'],
  eventId: string,
  timestamp: Date,
) => {
  const params = new URLSearchParams({
    event: eventId,
    startDate: new Date(timestamp.getTime() - AROUND_MS).toISOString(),
    endDate: new Date(timestamp.getTime() + AROUND_MS).toISOString(),
  })
  return `${explorerPath(organization)}?${params.toString()}`
}

// "meter_id" as "Meter ID", for a label.
export const formatKey = (key: string) =>
  key
    .split(/[_\s.-]+/)
    .filter(Boolean)
    .map((word) =>
      word.toLowerCase() === 'id'
        ? 'ID'
        : word.charAt(0).toUpperCase() + word.slice(1),
    )
    .join(' ')

const formatValue = (value: unknown) =>
  typeof value === 'string' ? value : JSON.stringify(value)

// What an event link shows while it is pointed at: its name, who sent it, and
// the first of what it carried.
const EventPreview = ({
  organization,
  eventId,
}: {
  organization: schemas['Organization']
  eventId: string
}) => {
  const { data: event, isError } = useEvent(organization.id, eventId)
  const metadata = Object.entries(event?.metadata ?? {})
  return (
    <EntityPreview isLoading={!event} isError={isError}>
      {event && (
        <>
          <EntityPreviewSection>
            <EntityPreviewTitle
              title={event.label}
              aside={
                <Text
                  as="span"
                  color="text-secondary"
                  fontVariantNumeric="tabular-nums"
                >
                  {new Date(event.timestamp).toLocaleString('en-US', {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                  })}
                </Text>
              }
            />
            {event.customer ? (
              // A plain link: a card of its own would close this one.
              <Link
                href={buildCustomerDashboardPath(
                  organization.slug,
                  event.customer,
                )}
                className="group/customer flex w-fit min-w-0 items-center gap-1.5"
              >
                <CircleUserRound className="dark:text-polar-500 size-3.5 shrink-0 text-gray-400 group-hover/customer:text-blue-500" />
                <Text color="text-secondary" lineClamp={1}>
                  {getCustomerLabel(event.customer)}
                </Text>
              </Link>
            ) : (
              <Text color="text-secondary" lineClamp={1}>
                {event.external_customer_id ?? 'No customer'}
              </Text>
            )}
          </EntityPreviewSection>
          {metadata.length > 0 && (
            <EntityPreviewSection divided>
              {metadata.slice(0, MAX_METADATA).map(([key, value]) => (
                <Box
                  key={key}
                  alignItems="baseline"
                  justifyContent="between"
                  gap="m"
                  minWidth={0}
                >
                  <Box flexShrink={0}>
                    <Text color="text-secondary">{formatKey(key)}</Text>
                  </Box>
                  <Box minWidth={0}>
                    <Text
                      fontFamily="mono"
                      fontSize={1}
                      lineHeight="snug"
                      lineClamp={1}
                    >
                      {formatValue(value)}
                    </Text>
                  </Box>
                </Box>
              ))}
              {metadata.length > MAX_METADATA && (
                <Text color="text-secondary">
                  {metadata.length - MAX_METADATA} more
                </Text>
              )}
            </EntityPreviewSection>
          )}
        </>
      )}
    </EntityPreview>
  )
}

// An event as a link to it in the event explorer, with a card about it and a
// menu.
export const EventEntityLink = ({
  organization,
  eventId,
  timestamp,
  event: givenEvent,
}: {
  organization: schemas['Organization']
  eventId: string
  timestamp: Date
  // When the event is at hand already, it isn't loaded again.
  event?: schemas['Event']
}) => {
  const { data: loadedEvent } = useEvent(
    organization.id,
    givenEvent ? '' : eventId,
  )
  const event = givenEvent ?? loadedEvent
  const menuItems: EntityMenuAction[] = [
    ...(event
      ? [
          {
            label: `All ${event.name} events`,
            href: `${explorerPath(organization)}?${new URLSearchParams({
              range: 'last3Months',
              eventTypes: event.name,
            }).toString()}`,
          },
        ]
      : []),
    ...(event?.customer
      ? [
          {
            label: "Customer's events",
            href: `${explorerPath(organization)}?${new URLSearchParams({
              range: 'last3Months',
              customerIds: event.customer.id,
            }).toString()}`,
          },
        ]
      : []),
    { label: 'Copy event ID', copy: eventId },
  ]

  return (
    <EntityLink
      kind="event"
      href={getEventHref(organization, eventId, timestamp)}
      menuItems={menuItems}
      preview={<EventPreview organization={organization} eventId={eventId} />}
    >
      {event?.label ?? 'Event'}
    </EntityLink>
  )
}
