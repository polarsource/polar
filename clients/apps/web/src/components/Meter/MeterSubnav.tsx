'use client'

import { schemas } from '@polar-sh/client'
import { Subnav, SubnavItem } from '@polar-sh/orbit'
import Link from 'next/link'
import { usePathname, useSearchParams } from 'next/navigation'

// The meter's sections: its overview, and everything it counted and who for.
export const MeterSubnav = ({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) => {
  const pathname = usePathname()
  // The list's filters and sorting go along, so the sidebar stays as it was.
  const query = useSearchParams().toString()
  const base = `/dashboard/${organization.slug}/products/meters/${meter.id}`
  const items = [
    { label: 'Overview', href: base },
    { label: 'Customers', href: `${base}/customers` },
    { label: 'Events', href: `${base}/events` },
  ]

  return (
    <Subnav label="Meter sections">
      {items.map(({ label, href }) => (
        <SubnavItem key={href} active={pathname === href}>
          <Link href={query ? `${href}?${query}` : href}>{label}</Link>
        </SubnavItem>
      ))}
    </Subnav>
  )
}
