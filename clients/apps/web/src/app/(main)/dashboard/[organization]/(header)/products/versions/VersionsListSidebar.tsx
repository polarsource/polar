'use client'

import { DraftGlyph } from '@/components/Layout/Dashboard/CatalogHoverCard'
import { useHasPermission } from '@/hooks/permissions'
import {
  uniqueCatalogs,
  useCatalogMigrations,
  useInfiniteCatalogs,
  useOutdatedCatalogSummary,
  useRemovedCatalogItems,
} from '@/hooks/queries/catalogs'
import { useInViewport } from '@/hooks/utils'
import { schemas } from '@polar-sh/client'
import { Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CircleCheck, History, Search, Trash } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { useParams, useSelectedLayoutSegment } from 'next/navigation'
import { useEffect, useState, type ReactNode } from 'react'
import { ChangeCounts } from './changes'
import { PublishedAt } from './PublishedAt'

// Every version of the catalog, the draft first, each opening beside the
// list. What versions removed for good has a page of its own at the foot.
export const VersionsListSidebar = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const segment = useSelectedLayoutSegment()
  const { id: selectedId } = useParams<{ id?: string }>()
  const [query, setQuery] = useState('')
  const {
    data,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
    isLoading,
    isError,
    refetch,
  } = useInfiniteCatalogs(organization.id)
  const { data: removed, isError: isRemovedError } = useRemovedCatalogItems(
    organization.id,
  )
  const { data: migrationPages } = useCatalogMigrations(organization.id)
  const migrations = migrationPages?.pages[0]
  const canMigrate = useHasPermission(organization.id, 'sales:manage')
  const { data: outdated } = useOutdatedCatalogSummary(
    organization.id,
    canMigrate && migrations?.items.length === 0,
  )
  const showMigrations =
    migrations?.items.length ||
    outdated?.subscriptions_count ||
    outdated?.customers_count
  const { ref: loadingRef, inViewport } = useInViewport<HTMLDivElement>()

  useEffect(() => {
    if (inViewport && hasNextPage && !isFetchingNextPage) fetchNextPage()
  }, [inViewport, hasNextPage, isFetchingNextPage, fetchNextPage])

  // Versions are searched by name among those loaded. A short result leaves
  // the end of the list in view, which loads the rest.
  const search = query.trim().toLowerCase()
  const catalogs = uniqueCatalogs(data?.pages ?? []).filter((catalog) =>
    (catalog.name ?? 'Untitled').toLowerCase().includes(search),
  )
  const versionsPath = `/dashboard/${organization.slug}/products/versions`

  return (
    <Box flexDirection="column" height="100%">
      <Box alignItems="center" paddingHorizontal="l" height={56} flexShrink={0}>
        <Text>Versions</Text>
      </Box>
      <Box
        alignItems="center"
        gap="s"
        paddingHorizontal="l"
        height={40}
        flexShrink={0}
        borderTopWidth={1}
        borderBottomWidth={1}
        borderStyle="solid"
        borderColor="border-secondary"
        color="text-tertiary"
      >
        <Search className="size-4 shrink-0" />
        <input
          className="dark:placeholder:text-polar-500 w-full border-0 bg-transparent p-0 text-sm text-black shadow-none ring-0 outline-none placeholder:text-gray-400 focus:ring-0 focus:outline-none dark:text-white"
          placeholder="Search versions"
          aria-label="Search versions"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </Box>

      <Box
        flexDirection="column"
        flexGrow={1}
        minHeight={0}
        overflowY="auto"
        paddingVertical="s"
      >
        {isLoading ? (
          <Box justifyContent="center" paddingVertical="2xl">
            <Spinner />
          </Box>
        ) : isError && !data ? (
          <Box alignItems="center" gap="s" padding="l">
            <Text color="muted">Could not load versions.</Text>
            <button
              type="button"
              className="cursor-pointer"
              onClick={() => refetch()}
            >
              <Text>Try again</Text>
            </button>
          </Box>
        ) : catalogs.length === 0 && !hasNextPage ? (
          <Box padding="l">
            <Text color="muted">
              {search ? 'No versions match' : 'No versions yet'}
            </Text>
          </Box>
        ) : (
          catalogs.map((catalog) => (
            <VersionRow
              key={catalog.id}
              href={`${versionsPath}/${catalog.id}`}
              selected={selectedId === catalog.id}
              title={catalog.name ?? 'Untitled'}
            >
              <Status catalog={catalog} />
              <ChangeCounts catalog={catalog} />
            </VersionRow>
          ))
        )}
        {hasNextPage && (
          <div ref={loadingRef}>
            <Box justifyContent="center" paddingVertical="l">
              <Spinner />
            </Box>
          </div>
        )}
      </Box>

      {/* Kept when the count fails to load, so its page can ask again. */}
      {removed?.length || isRemovedError || showMigrations ? (
        <Box
          flexDirection="column"
          flexShrink={0}
          paddingVertical="s"
          borderTopWidth={1}
          borderStyle="solid"
          borderColor="border-secondary"
        >
          {showMigrations ? (
            <VersionRow
              href={`${versionsPath}/migrations`}
              selected={segment === 'migrations'}
              title="Migrations"
            >
              <Box as="span" display="flex" alignItems="center" columnGap="xs">
                <History size={12} aria-hidden />
                <Text as="span" color="inherit" variant="caption">
                  {!migrations?.items.length
                    ? 'Ready to migrate'
                    : migrations.items[0].status === 'running'
                      ? 'Running…'
                      : `${migrations.pagination.total_count} ${migrations.pagination.total_count === 1 ? 'migration' : 'migrations'}`}
                </Text>
              </Box>
            </VersionRow>
          ) : null}
          {removed?.length || isRemovedError ? (
            <VersionRow
              href={`${versionsPath}/removed`}
              selected={segment === 'removed'}
              title="Removed"
            >
              <Box as="span" display="flex" alignItems="center" columnGap="xs">
                <Trash size={12} aria-hidden />
                <Text as="span" color="inherit" variant="caption">
                  {removed
                    ? `${removed.length} ${removed.length === 1 ? 'item' : 'items'}`
                    : 'Could not load'}
                </Text>
              </Box>
            </VersionRow>
          ) : null}
        </Box>
      ) : null}
    </Box>
  )
}

const VersionRow = ({
  href,
  selected,
  title,
  children,
}: {
  href: string
  selected: boolean
  title: string
  children: ReactNode
}) => (
  <Link
    href={href}
    aria-current={selected ? 'page' : undefined}
    className={`dark:hover:bg-polar-800 mx-2 my-px block rounded-lg hover:bg-gray-100 ${selected ? 'dark:bg-polar-800 bg-gray-100' : ''}`}
  >
    <Box
      flexDirection="column"
      rowGap="xs"
      paddingHorizontal="m"
      paddingVertical="s"
    >
      <Text truncate>{title}</Text>
      <Box
        alignItems="center"
        justifyContent="between"
        columnGap="m"
        color="text-secondary"
      >
        {children}
      </Box>
    </Box>
  </Link>
)

// The draft and the current version say so; the rest say when they were
// published.
const Status = ({ catalog }: { catalog: schemas['Catalog'] }) => {
  if (catalog.status === 'draft' || catalog.status === 'live') {
    const Icon = catalog.status === 'draft' ? DraftGlyph : CircleCheck
    return (
      <Box as="span" display="flex" alignItems="center" columnGap="xs">
        <Icon size={12} aria-hidden />
        <Text as="span" color="inherit" variant="caption">
          {catalog.status === 'draft' ? 'Draft' : 'Current'}
        </Text>
      </Box>
    )
  }
  return (
    <Text as="span" color="inherit" variant="caption" tabularNums>
      <PublishedAt catalog={catalog} />
    </Text>
  )
}
