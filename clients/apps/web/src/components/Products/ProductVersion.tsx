'use client'

import { versionsHref } from '@/components/Layout/Dashboard/CatalogHoverCard'
import { EntityLink } from '@/components/Shared/EntityLink'
import { useCatalog, useCatalogVersionLabels } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'

type VersionedProduct = Pick<schemas['Product'], 'catalog_id' | 'is_current'>

// Which catalog version a product comes from, for a product managed in code.
// Others have no versions to tell apart.
export const useProductVersion = (
  organization: schemas['Organization'],
  product: VersionedProduct,
) => {
  const { data: catalogs } = useCatalogVersionLabels(organization)
  const listed = product.catalog_id
    ? catalogs?.get(product.catalog_id)
    : undefined
  // The shared lookup holds the newest versions only. An older one is asked
  // for by itself.
  const { data: older } = useCatalog(
    catalogs && !listed ? product.catalog_id : null,
  )
  const catalog = listed ?? older
  if (!catalog || !product.catalog_id) return null
  return {
    name: catalog.name ?? 'Untitled',
    href: versionsHref(organization, { id: product.catalog_id }),
    state: product.is_current
      ? 'Current'
      : catalog.status === 'draft'
        ? 'Draft'
        : 'Archived',
  }
}

export const showsProductVersion = (organization: schemas['Organization']) =>
  !!organization.feature_settings?.config_as_code_enabled

// A product's version as a link to its version page, for a details grid.
export const ProductVersionLink = ({
  organization,
  product,
}: {
  organization: schemas['Organization']
  product: VersionedProduct
}) => {
  const version = useProductVersion(organization, product)
  if (!version) return <Text color="text-secondary">—</Text>
  return (
    <Link href={version.href}>
      <Box
        as="span"
        display="inline-flex"
        alignItems="center"
        columnGap="s"
        maxWidth="100%"
      >
        <Text as="span" fontSize={3} lineClamp={1}>
          {version.name}
        </Text>
        <Box as="span" display="inline-flex" flexShrink={0}>
          <ArrowUpRight size={16} />
        </Box>
      </Box>
    </Link>
  )
}

// The same, as an entity link for a side panel.
export const ProductVersionEntityLink = ({
  organization,
  product,
}: {
  organization: schemas['Organization']
  product: VersionedProduct
}) => {
  const version = useProductVersion(organization, product)
  if (!version) return <Text color="text-secondary">—</Text>
  return (
    <EntityLink kind="version" href={version.href}>
      {version.name}
    </EntityLink>
  )
}
