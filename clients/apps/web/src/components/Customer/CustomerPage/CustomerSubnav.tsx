'use client'

import { schemas } from '@polar-sh/client'
import {
  DashboardHeaderNav,
  DashboardHeaderNavItem,
} from '@/components/Layout/DashboardHeaderNav'
import Link from 'next/link'
import { usePathname, useSearchParams } from 'next/navigation'
import { useHasPermission } from '@/hooks/permissions'
import { buildCustomerEventsPath } from '@/utils/event'
import { CUSTOMER_METRICS_QUERY_PARAMS } from './useCustomerMetricsParams'

interface CustomerSubnavProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

export const CustomerSubnav = ({
  organization,
  customer,
}: CustomerSubnavProps) => {
  const pathname = usePathname()
  const searchParams = useSearchParams()
  const base = `/dashboard/${organization.slug}/customers/${customer.id}`
  const canReadAnalytics = useHasPermission(organization.id, 'analytics:read')

  const items = [
    { label: 'Overview', href: base },
    { label: 'Usage', href: `${base}/usage` },
    {
      label: 'Events',
      href: canReadAnalytics
        ? buildCustomerEventsPath(organization.slug, customer.id)
        : `${base}/events`,
      external: canReadAnalytics,
    },
    ...(customer.type === 'team'
      ? [{ label: 'Members', href: `${base}/members` }]
      : []),
  ]

  const metricsParams = new URLSearchParams()
  for (const key of CUSTOMER_METRICS_QUERY_PARAMS) {
    const value = searchParams.get(key)
    if (value) {
      metricsParams.set(key, value)
    }
  }
  const query = metricsParams.size > 0 ? `?${metricsParams.toString()}` : ''

  return (
    <DashboardHeaderNav label="Customer sections">
      {items.map(({ label, href, external }) => (
        <DashboardHeaderNavItem key={href} active={pathname === href}>
          <Link href={external ? href : `${href}${query}`}>{label}</Link>
        </DashboardHeaderNavItem>
      ))}
    </DashboardHeaderNav>
  )
}
