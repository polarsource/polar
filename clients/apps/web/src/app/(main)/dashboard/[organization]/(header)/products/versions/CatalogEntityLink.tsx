'use client'

import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import { EntityLink } from '@/components/Shared/EntityLink'
import { schemas } from '@polar-sh/client'

const paths = { product: '', benefit: '/benefits', meter: '/meters' } as const

// Something a version holds, as a link to its page.
export const CatalogEntityLink = ({
  organization,
  resource,
  id,
  name,
  recurringInterval,
  muted,
}: {
  organization: schemas['Organization']
  resource: keyof typeof paths
  id: string
  name: string
  // Known for a product read from a version's config, which tells a
  // subscription's mark from a one-time purchase's.
  recurringInterval?: string | null
  muted?: boolean
}) =>
  resource === 'product' && recurringInterval !== undefined ? (
    <ProductEntityLink
      organization={organization}
      product={{ id, name, recurring_interval: recurringInterval }}
      muted={muted}
    />
  ) : (
    <EntityLink
      kind={resource}
      href={`/dashboard/${organization.slug}/products${paths[resource]}/${id}`}
      muted={muted}
    >
      {name}
    </EntityLink>
  )
