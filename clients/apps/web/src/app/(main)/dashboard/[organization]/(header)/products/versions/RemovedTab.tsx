'use client'

import { useRemovedCatalogItems } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Alert, Grid, List, ListItem, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { CatalogEntityLink } from './CatalogEntityLink'

type RemovedItem = schemas['RemovedCatalogItem']

const sections = [
  { resource: 'product', title: 'Products' },
  { resource: 'benefit', title: 'Benefits' },
  { resource: 'meter', title: 'Meters' },
] as const

const paths = { product: '', benefit: '/benefits', meter: '/meters' } as const

const usage = {
  product: 'subscribed',
  benefit: 'with access',
  meter: 'billed',
} as const

const columns = {
  base: 'minmax(0, 1fr) 112px 16px',
  md: 'minmax(0, 1fr) 160px 112px 16px',
}

const RemovedRow = ({
  organization,
  item,
}: {
  organization: schemas['Organization']
  item: RemovedItem
}) => {
  const router = useRouter()
  const href = `/dashboard/${organization.slug}/products${paths[item.resource]}/${item.last_item_id}`
  const stop = (event: React.MouseEvent) => event.stopPropagation()
  return (
    <ListItem onSelect={() => router.push(href)}>
      <Grid
        templateColumns={columns}
        columnGap="l"
        alignItems="center"
        width="100%"
      >
        <Box minWidth={0}>
          <CatalogEntityLink
            organization={organization}
            resource={item.resource}
            id={item.last_item_id}
            name={item.name}
            muted={!item.customers_count}
          />
        </Box>
        <Box display={{ base: 'none', md: 'flex' }} minWidth={0}>
          <Text
            color="text-secondary"
            lineClamp={1}
            title={`Removed in ${item.removed_in_catalog.name ?? 'Untitled'}`}
          >
            <Link
              href={`/dashboard/${organization.slug}/products/versions/${item.removed_in_catalog.id}`}
              onClick={stop}
              className="hover:underline hover:decoration-current/30 hover:underline-offset-4"
            >
              {item.removed_in_catalog.name ?? 'Untitled'}
            </Link>
          </Text>
        </Box>
        <Box justifyContent="end" minWidth={0}>
          <Text fontVariantNumeric="tabular-nums" lineClamp={1}>
            {item.customers_count
              ? `${item.customers_count.toLocaleString()} ${usage[item.resource]}`
              : null}
          </Text>
        </Box>
        <Text color="text-secondary">
          <ChevronRight size={16} aria-hidden="true" />
        </Text>
      </Grid>
    </ListItem>
  )
}

const RemovedSection = ({
  organization,
  title,
  items,
}: {
  organization: schemas['Organization']
  title: string
  items: RemovedItem[]
}) => {
  if (!items.length) return null
  return (
    <Box as="section" flexDirection="column" rowGap="m">
      <Text as="h2" fontSize={3} textWrap="pretty">
        {title}
      </Text>
      <List size="small">
        {items.map((item) => (
          <RemovedRow
            key={`${item.resource}:${item.external_id}`}
            organization={organization}
            item={item}
          />
        ))}
      </List>
    </Box>
  )
}

// Stable sort: items without customers keep the newest-removal-first API order
const byCustomersCount = (a: RemovedItem, b: RemovedItem) =>
  b.customers_count - a.customers_count

const LoadError = ({ retry }: { retry: () => void }) => (
  <Alert
    variant="danger"
    title="Could not load removed items"
    actions={[{ text: 'Retry', onClick: retry }]}
  />
)

const KeepNote = () => (
  <Text fontSize={3} textWrap="pretty" color="text-secondary">
    Customers keep removed items until they cancel or switch.
  </Text>
)

export const RemovedTab = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const {
    data: removed,
    isError,
    refetch,
  } = useRemovedCatalogItems(organization.id)

  if (isError) return <LoadError retry={() => refetch()} />

  if (!removed) return null

  return (
    <Box flexDirection="column" rowGap="2xl">
      <KeepNote />
      {sections.map(({ resource, title }) => (
        <RemovedSection
          key={resource}
          organization={organization}
          title={title}
          items={removed
            .filter((item) => item.resource === resource)
            .sort(byCustomersCount)}
        />
      ))}
    </Box>
  )
}

export const RemovedProducts = ({
  organization,
  query,
}: {
  organization: schemas['Organization']
  query: string | null
}) => {
  const {
    data: removed,
    isError,
    refetch,
  } = useRemovedCatalogItems(organization.id)

  if (isError) return <LoadError retry={() => refetch()} />

  if (!removed) return null

  const search = query?.toLowerCase() ?? ''
  const items = removed
    .filter(
      (item) =>
        item.resource === 'product' && item.name.toLowerCase().includes(search),
    )
    .sort(byCustomersCount)

  if (!items.length) {
    return (
      <Text color="text-secondary">
        {query
          ? 'No removed products match your search query'
          : 'No products have been removed'}
      </Text>
    )
  }

  return (
    <Box flexDirection="column" rowGap="l">
      <KeepNote />
      <List size="small">
        {items.map((item) => (
          <RemovedRow
            key={item.external_id}
            organization={organization}
            item={item}
          />
        ))}
      </List>
    </Box>
  )
}
