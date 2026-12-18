'use client'

import { EntityLink } from '@/components/Shared/EntityLink'
import { type EntityLinkMenuItem } from '@/components/Shared/EntityLinkMenu'
import {
  EntityPreview,
  EntityPreviewSection,
  EntityPreviewTitle,
} from '@/components/Shared/EntityPreview'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  FileText,
  RefreshCw,
  ShoppingCart,
  ShortText,
} from '@polar-sh/orbit/icons'
import { useMountTime } from '@polar-sh/ui/hooks/useMountTime'
import { format } from 'date-fns'
import { type ReactNode } from 'react'

const formatDay = (date: Date) => format(date, 'MMM d')
const formatMoment = (date: Date) => format(date, 'MMM d, yyyy HH:mm')

const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <Box justifyContent="between" gap="m">
    <Text color="muted">{label}</Text>
    {children}
  </Box>
)

// A billing period as a link to its events in the event explorer: the
// customer's events the meter counts, between its start and end. Its menu
// leads to everything else that happened in it.
export const BillingPeriodEntityLink = ({
  organization,
  meter,
  start,
  end,
  customerId,
  orderId,
}: {
  organization: schemas['Organization']
  meter: Pick<schemas['Meter'], 'id'>
  start: string
  end: string | null
  customerId?: string
  orderId?: string | null
}) => {
  const mountTime = useMountTime()
  const from = new Date(start)
  const to = end ? new Date(end) : null
  const dashboard = `/dashboard/${organization.slug}`
  // The stretches of time around the period a list can be narrowed to, as
  // the timestamp menu offers them around a moment. One still running ends
  // at `now`.
  const ranges = [
    { label: 'in this period', get: (now: Date) => ({ from, to: to ?? now }) },
    { label: 'since this period', get: (now: Date) => ({ from, to: now }) },
    {
      label: 'up to this period',
      get: (now: Date) => ({
        from: new Date(organization.created_at),
        to: to ?? now,
      }),
    },
  ]
  const rangeHref = (
    path: string,
    fromKey: string,
    toKey: string,
    extra: Record<string, string>,
    range: { from: Date; to: Date },
  ) =>
    `${path}${path.includes('?') ? '&' : '?'}${new URLSearchParams({
      ...extra,
      [fromKey]: range.from.toISOString(),
      [toKey]: range.to.toISOString(),
    }).toString()}`
  // Menu items work their URL out when picked, so a running range ends then.
  const links = (
    verb: string,
    path: string,
    fromKey: string,
    toKey: string,
    extra: Record<string, string> = {},
  ) =>
    ranges.map(({ label, get }) => ({
      label: `${verb} ${label}`,
      href: () => rangeHref(path, fromKey, toKey, extra, get(new Date())),
    }))

  // The customer's events the meter counts, the way the period is measured.
  const eventFilters = {
    meterId: meter.id,
    ...(customerId ? { customerIds: customerId } : {}),
  }
  const eventsHref = rangeHref(
    `${dashboard}/analytics/events`,
    'startDate',
    'endDate',
    eventFilters,
    ranges[0].get(mountTime),
  )

  const menuItems: EntityLinkMenuItem[] = [
    { label: 'Copy period start', copy: from.toISOString() },
    ...(to ? [{ label: 'Copy period end', copy: to.toISOString() }] : []),
    ...(orderId
      ? [{ label: 'View order', href: `${dashboard}/sales/${orderId}` }]
      : []),
    {
      label: 'Events',
      icon: <ShortText />,
      items: links(
        'Sent',
        `${dashboard}/analytics/events`,
        'startDate',
        'endDate',
        eventFilters,
      ),
    },
    {
      label: 'Subscriptions',
      icon: <RefreshCw />,
      items: links(
        'Started',
        `${dashboard}/sales/subscriptions?view=table`,
        'started_after',
        'started_before',
      ),
    },
    {
      label: 'Orders',
      icon: <FileText />,
      items: links('Created', `${dashboard}/sales`, 'startDate', 'endDate'),
    },
    {
      label: 'Checkouts',
      icon: <ShoppingCart />,
      items: links(
        'Created',
        `${dashboard}/sales/checkouts`,
        'created_after',
        'created_before',
      ),
    },
  ]

  return (
    <EntityLink
      kind="period"
      href={eventsHref}
      menuItems={menuItems}
      preview={
        <EntityPreview isLoading={false} isError={false}>
          <EntityPreviewSection>
            <EntityPreviewTitle
              title={`${formatDay(from)} – ${to ? formatDay(to) : 'now'}`}
            />
            <Row label="Starts">
              <Text tabularNums>{formatMoment(from)}</Text>
            </Row>
            <Row label="Ends">
              <Text tabularNums color={to ? 'default' : 'muted'}>
                {to ? formatMoment(to) : 'Ongoing'}
              </Text>
            </Row>
          </EntityPreviewSection>
        </EntityPreview>
      }
    >
      {formatDay(from)} – {to ? formatDay(to) : 'now'}
    </EntityLink>
  )
}
