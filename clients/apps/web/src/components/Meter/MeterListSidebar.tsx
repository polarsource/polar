'use client'

import { formatRelativeShort } from '@/components/Events/timestampFormat'
import { useNow } from '@/components/Events/TimestampDetails'
import { DraftChangesCard } from '@/components/Products/DraftChangesNotice'
import { useMetersActivity, useMetersInfinite } from '@/hooks/queries/meters'
import { useInViewport } from '@/hooks/utils'
import { schemas } from '@polar-sh/client'
import { Button, Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  ArrowDown,
  ArrowUp,
  Check,
  Funnel,
  Plus,
  Search,
} from '@polar-sh/orbit/icons'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@polar-sh/ui/components/ui/dropdown-menu'
import Link from 'next/link'
import { useParams, useSearchParams } from 'next/navigation'
import { parseAsStringLiteral, useQueryState } from 'nuqs'
import { useEffect } from 'react'
import { AGGREGATION_ICONS, getAggregationLabel } from './meterDefinition'

const ARCHIVED_FILTERS = [
  { value: 'active', label: 'Active' },
  { value: 'archived', label: 'Archived' },
  { value: 'all', label: 'All' },
] as const

// Spreads the rest, so a menu trigger can put its props on the button.
const HeaderButton = ({
  label,
  children,
  ...props
}: {
  label: string
  children: React.ReactNode
} & Omit<React.ComponentProps<typeof Button>, 'children'>) => (
  <Button
    size="icon"
    variant="ghost"
    className="h-7 w-7 [&_svg]:size-4!"
    aria-label={label}
    title={label}
    {...props}
  >
    {children}
  </Button>
)

export const MeterListSidebar = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  const searchParams = useSearchParams()
  const { meterId: selectedMeterId } = useParams<{ meterId?: string }>()
  const now = useNow(60_000)

  const [sorting, setSorting] = useQueryState(
    'sorting',
    parseAsStringLiteral([
      'created_at',
      '-created_at',
      'name',
      '-name',
    ] as const).withDefault('-created_at'),
  )
  const [query, setQuery] = useQueryState('query', { defaultValue: '' })
  const [archivedFilter, setArchivedFilter] = useQueryState(
    'filter',
    parseAsStringLiteral(['all', 'active', 'archived'] as const).withDefault(
      'active',
    ),
  )

  const { data, hasNextPage, fetchNextPage, isFetchingNextPage, isLoading } =
    useMetersInfinite(organization.id, {
      sorting: [sorting],
      query,
      is_archived:
        archivedFilter === 'all' ? undefined : archivedFilter === 'archived',
    })
  const meters = data?.pages.flatMap((page) => page.items) ?? []
  const { data: activity } = useMetersActivity(
    meters.map(({ id }) => id),
    { keepPrevious: true },
  )

  const { ref: loadingRef, inViewport } = useInViewport()
  useEffect(() => {
    if (inViewport && hasNextPage && !isFetchingNextPage) {
      fetchNextPage()
    }
  }, [inViewport, hasNextPage, isFetchingNextPage, fetchNextPage])

  const queryString = searchParams.toString()
  const ascending = sorting === 'created_at'

  return (
    <Box flexDirection="column" height="100%">
      <Box
        alignItems="center"
        justifyContent="between"
        gap="s"
        paddingLeft="l"
        paddingRight="m"
        height={56}
        flexShrink={0}
      >
        <Text>Meters</Text>
        <Box alignItems="center">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <HeaderButton label="Filter meters">
                <Funnel />
              </HeaderButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {ARCHIVED_FILTERS.map(({ value, label }) => (
                <DropdownMenuItem
                  key={value}
                  onClick={() => setArchivedFilter(value)}
                >
                  <Check
                    className={
                      archivedFilter === value ? 'size-4' : 'invisible size-4'
                    }
                  />
                  {label}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <HeaderButton
            label={ascending ? 'Oldest first' : 'Newest first'}
            onClick={() => setSorting(ascending ? '-created_at' : 'created_at')}
          >
            {ascending ? <ArrowUp /> : <ArrowDown />}
          </HeaderButton>
          {!managedAsCode && (
            <Link
              href={`/dashboard/${organization.slug}/products/meters/create`}
            >
              <HeaderButton label="New meter">
                <Plus />
              </HeaderButton>
            </Link>
          )}
        </Box>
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
          placeholder="Search meters"
          value={query}
          onChange={(event) => setQuery(event.target.value || null)}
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
        ) : meters.length === 0 ? (
          <Box padding="l">
            <Text color="text-secondary">
              {query || archivedFilter !== 'active'
                ? 'No meters match'
                : 'No meters yet'}
            </Text>
          </Box>
        ) : (
          meters.map((meter) => {
            const lastEventAt = activity?.[meter.id]?.at
            const href = `/dashboard/${organization.slug}/products/meters/${meter.id}${queryString ? `?${queryString}` : ''}`
            const selected = selectedMeterId === meter.id
            const Icon = AGGREGATION_ICONS[meter.aggregation.func]
            return (
              <Link
                key={meter.id}
                href={href}
                className={`dark:hover:bg-polar-800 mx-2 my-px block rounded-lg hover:bg-gray-100 ${selected ? 'dark:bg-polar-800 bg-gray-100' : ''}`}
              >
                <Box gap="m" paddingHorizontal="m" paddingVertical="s">
                  <Box color="text-tertiary" paddingTop="xs" flexShrink={0}>
                    <Icon className="size-3.5" />
                  </Box>
                  <Box flexDirection="column" minWidth={0} flexGrow={1}>
                    <Box alignItems="center" justifyContent="between" gap="s">
                      <Text
                        lineClamp={1}
                        color={
                          meter.archived_at ? 'text-secondary' : 'text-primary'
                        }
                      >
                        {meter.name}
                      </Text>
                      {activity && (
                        <Box flexShrink={0}>
                          <Text
                            fontSize={1}
                            lineHeight="snug"
                            color="text-secondary"
                            fontVariantNumeric="tabular-nums"
                          >
                            {lastEventAt
                              ? formatRelativeShort(lastEventAt, now)
                              : 'No events'}
                          </Text>
                        </Box>
                      )}
                    </Box>
                    <Text
                      fontSize={1}
                      lineHeight="snug"
                      color="text-secondary"
                      lineClamp={1}
                    >
                      {meter.archived_at
                        ? 'Archived'
                        : getAggregationLabel(meter.aggregation)}
                    </Text>
                  </Box>
                </Box>
              </Link>
            )
          })
        )}
        {hasNextPage && (
          <div ref={loadingRef}>
            <Box justifyContent="center" paddingVertical="l">
              <Spinner />
            </Box>
          </div>
        )}
      </Box>
      <DraftChangesCard organization={organization} resource="meters" />
    </Box>
  )
}
