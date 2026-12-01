'use client'

import { ManagedAsCodeHint } from '@/components/Dashboard/ManagedAsCodeBadge'
import {
  DraftContents,
  versionsHref,
} from '@/components/Layout/Dashboard/CatalogHoverCard'
import {
  DashboardHeaderAction,
  DashboardPageContent,
} from '@/components/Layout/DashboardHeader'
import { DashboardBody } from '@/components/Layout/DashboardLayout'
import Pagination from '@/components/Pagination/Pagination'
import {
  BulkArchiveAction,
  BulkArchiveProductsModal,
} from '@/components/Products/BulkArchiveProductsModal'
import { ProductsTable } from '@/components/Products/ProductsTable/ProductsTable'
import { useCatalogs } from '@/hooks/queries/catalogs'
import { useProducts } from '@/hooks/queries/products'
import { useDataTableQueryState } from '@/hooks/useDataTableQueryState'
import { useSelection } from '@/hooks/useSelection'
import { RemovedProducts } from './versions/RemovedTab'
import useDebounce from '@/utils/useDebounce'
import { type Filter } from '@/components/Shared/FilterPopover'
import { getAPIParams } from '@/utils/datatable'
import {
  AddOutlined,
  ChevronsUpDown,
  CircleDashed,
  HiveOutlined,
  Rows3,
} from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ShadowBoxOnMd } from '@polar-sh/ui/components/atoms/ShadowBox'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { parseAsString, parseAsStringLiteral, useQueryStates } from 'nuqs'
import { useCallback, useMemo, useState } from 'react'

const showValues = ['all', 'active', 'archived', 'removed'] as const
type ShowValue = (typeof showValues)[number]

const showOptions: Record<'classic' | 'asCode', [ShowValue, string][]> = {
  classic: [
    ['all', 'All'],
    ['active', 'Active'],
    ['archived', 'Archived'],
  ],
  asCode: [
    ['active', 'Current'],
    ['removed', 'Removed'],
  ],
}

const SORT_OPTIONS = [
  { value: 'name', label: 'Name A-Z' },
  { value: '-name', label: 'Name Z-A' },
  { value: '-created_at', label: 'Newest' },
  { value: 'created_at', label: 'Oldest' },
  { value: 'price_amount', label: 'Price: Low to High' },
  { value: '-price_amount', label: 'Price: High to Low' },
]
const PAGE_SIZE_OPTIONS = ['20', '50', '100'].map((value) => ({
  value,
  label: value,
}))

const filterParsers = {
  query: parseAsString,
  show: parseAsStringLiteral(showValues).withDefault('active'),
}

export default function ClientPage({
  organization: org,
}: {
  organization: schemas['Organization']
}) {
  const { pagination, setPagination, sorting, setSorting, resetPage } =
    useDataTableQueryState({
      defaultSorting: [{ id: 'name', desc: false }],
    })

  const [{ query, show: requestedShow }, setFilters] =
    useQueryStates(filterParsers)

  const searchParams = useSearchParams()
  const managedAsCode = org.feature_settings?.config_as_code_enabled ?? false
  const options = showOptions[managedAsCode ? 'asCode' : 'classic']
  const show = options.some(([value]) => value === requestedShow)
    ? requestedShow
    : 'active'

  const onPageChange = useCallback(
    (page: number) =>
      setPagination((prev) => ({ ...prev, pageIndex: page - 1 })),
    [setPagination],
  )

  const onLimitChange = useCallback(
    (limit: string) =>
      setPagination({ pageIndex: 0, pageSize: parseInt(limit) }),
    [setPagination],
  )

  const onSortingChange = useCallback(
    (value: string) => {
      const desc = value.startsWith('-')
      const id = desc ? value.slice(1) : value
      setSorting([{ id, desc }])
    },
    [setSorting],
  )

  const onShowChange = useCallback(
    (value: string) => {
      setFilters({ show: value as ShowValue })
      resetPage()
    },
    [setFilters, resetPage],
  )

  const currentSortingValue =
    sorting.length > 0
      ? `${sorting[0].desc ? '-' : ''}${sorting[0].id}`
      : 'name'

  const onQueryChange = (value: string | null) => {
    setFilters({ query: value })
    resetPage()
  }
  const debouncedQuery = useDebounce(query, 500)

  const products = useProducts(org.id, {
    ...getAPIParams(pagination, sorting),
    query: debouncedQuery ?? undefined,
    is_archived: show === 'all' ? null : show === 'active' ? false : true,
  })

  const { data: latestCatalogs } = useCatalogs(org.id, 1, 1)
  const draft = latestCatalogs?.items.find(({ status }) => status === 'draft')
  const showDraftEmptyState =
    !!draft && !query && show !== 'archived' && show !== 'removed'

  const items = useMemo(
    () =>
      [...(products.data?.items ?? [])].sort(
        (a, b) => Number(a.is_archived) - Number(b.is_archived),
      ),
    [products.data],
  )

  const selection = useSelection({
    items,
    getId: (product) => product.id,
    resetKey: `${query ?? ''}|${show}`,
  })

  const activeSelected = selection.selected.filter(
    (product) => !product.is_archived,
  )
  const archivedSelected = selection.selected.filter(
    (product) => product.is_archived,
  )

  const [confirmingAction, setConfirmingAction] =
    useState<BulkArchiveAction | null>(null)

  const isMixedSelection =
    activeSelected.length > 0 && archivedSelected.length > 0

  const filters: Filter[] = [
    {
      key: 'show',
      label: 'Status',
      icon: <CircleDashed className="size-4" />,
      type: 'single',
      options: options.map(([value, label]) => ({ value, label })),
      value: show,
      defaultValue: 'active',
      onChange: (value) => onShowChange(value ?? 'active'),
    },
    ...(show !== 'removed'
      ? [
          {
            key: 'sort',
            label: 'Sort',
            icon: <ChevronsUpDown className="size-4" />,
            type: 'single' as const,
            options: SORT_OPTIONS,
            value: currentSortingValue,
            defaultValue: 'name',
            onChange: (value: string | null) =>
              onSortingChange(value ?? 'name'),
          },
        ]
      : []),
    ...(show !== 'removed' && (products.data?.pagination.total_count ?? 0) > 20
      ? [
          {
            key: 'limit',
            label: 'Per page',
            icon: <Rows3 className="size-4" />,
            type: 'single' as const,
            options: PAGE_SIZE_OPTIONS,
            value: pagination.pageSize.toString(),
            defaultValue: '20',
            onChange: (value: string | null) => onLimitChange(value ?? '20'),
          },
        ]
      : []),
  ]
  const hasActiveFilters = show !== 'active' || currentSortingValue !== 'name'

  return (
    <DashboardBody
      bulk={{
        count: selection.count,
        pageSelectedCount: selection.pageSelectedCount,
        pageSize: selection.pageSize,
        onPageSelectedChange: selection.setPageSelected,
        onClear: selection.clear,
        actions: (
          <>
            {activeSelected.length > 0 && (
              <Button
                variant="destructive"
                onClick={() => setConfirmingAction('archive')}
              >
                Archive
                {isMixedSelection ? ` (${activeSelected.length})` : ''}
              </Button>
            )}
            {archivedSelected.length > 0 && (
              <Button
                variant="secondary"
                onClick={() => setConfirmingAction('unarchive')}
              >
                Unarchive
                {isMixedSelection ? ` (${archivedSelected.length})` : ''}
              </Button>
            )}
          </>
        ),
      }}
      flush
      wide
      wrapperClassName="gap-0 pt-0"
      filters={filters}
      onResetFilters={
        hasActiveFilters
          ? () => {
              onShowChange('active')
              onSortingChange('name')
            }
          : undefined
      }
      search={{
        value: query,
        onChange: onQueryChange,
        placeholder: 'Search products',
      }}
      header={
        managedAsCode ? undefined : (
          <DashboardHeaderAction
            icon={<AddOutlined />}
            href={`/dashboard/${org.slug}/products/new`}
          >
            New Product
          </DashboardHeaderAction>
        )
      }
    >
      <div className="flex flex-col">
        {show === 'removed' ? (
          <DashboardPageContent>
            <div className="pt-6">
              <RemovedProducts organization={org} query={query} />
            </div>
          </DashboardPageContent>
        ) : items.length > 0 ? (
          <Pagination
            currentPage={pagination.pageIndex + 1}
            pageSize={pagination.pageSize}
            totalCount={products.data?.pagination.total_count || 0}
            currentURL={searchParams}
            onPageChange={onPageChange}
          >
            <ProductsTable
              inset="page"
              organization={org}
              products={items}
              selection={
                managedAsCode
                  ? null
                  : {
                      isSelected: selection.isSelected,
                      onToggle: (product, event) =>
                        selection.toggle(product, {
                          shiftKey: event.shiftKey,
                        }),
                      anySelected: selection.count > 0,
                    }
              }
            />
          </Pagination>
        ) : showDraftEmptyState ? (
          <DashboardPageContent>
            <div className="pt-6">
              <ShadowBoxOnMd className="items-center justify-center md:flex md:flex-col md:py-48">
                <Box flexDirection="column" alignItems="center" rowGap="xl">
                  <HiveOutlined
                    className="dark:text-polar-600 text-5xl text-gray-300"
                    fontSize="large"
                  />
                  <Box
                    flexDirection="column"
                    alignItems="center"
                    rowGap="s"
                    textAlign="center"
                  >
                    <Text as="h3" variant="heading-xs">
                      Your products are in a draft
                    </Text>
                    <DraftContents organization={org} draft={draft} />
                    <Text color="muted">
                      Publish the draft to make them live.
                    </Text>
                  </Box>
                  <Link href={versionsHref(org, draft)}>
                    <Button role="link" variant="secondary">
                      Review draft
                    </Button>
                  </Link>
                </Box>
              </ShadowBoxOnMd>
            </div>
          </DashboardPageContent>
        ) : (
          <DashboardPageContent>
            <div className="pt-6">
              <ShadowBoxOnMd className="items-center justify-center gap-y-6 md:flex md:flex-col md:py-48">
                <HiveOutlined
                  className="dark:text-polar-600 text-5xl text-gray-300"
                  fontSize="large"
                />
                <div className="flex flex-col items-center gap-y-6">
                  <div className="flex flex-col items-center gap-y-2">
                    <h3 className="text-lg font-medium">No products found</h3>
                    <p className="dark:text-polar-500 text-gray-500">
                      {query
                        ? 'No products match your search query'
                        : 'Start selling digital products today'}
                    </p>
                  </div>
                  {managedAsCode && !query && (
                    <ManagedAsCodeHint resource="products" />
                  )}
                  {!managedAsCode && !query && (
                    <Link href={`/dashboard/${org.slug}/products/new`}>
                      <Button role="link" variant="secondary">
                        <span>Create Product</span>
                      </Button>
                    </Link>
                  )}
                </div>
              </ShadowBoxOnMd>
            </div>
          </DashboardPageContent>
        )}
      </div>
      {confirmingAction ? (
        <BulkArchiveProductsModal
          action={confirmingAction}
          products={
            confirmingAction === 'archive' ? activeSelected : archivedSelected
          }
          hide={() => setConfirmingAction(null)}
          onComplete={selection.clear}
        />
      ) : null}
    </DashboardBody>
  )
}
