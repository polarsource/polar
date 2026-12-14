'use client'

import { hasCatalogVersioning } from '@/utils/catalog'
import { ManagedAsCodeHint } from '@/components/Dashboard/ManagedAsCodeBadge'
import { BulkActionBar } from '@/components/BulkActions/BulkActionBar'
import {
  DraftContents,
  versionsHref,
} from '@/components/Layout/Dashboard/CatalogHoverCard'
import { DraftChangesStrip } from '@/components/Products/DraftChangesNotice'
import { DashboardBody } from '@/components/Layout/DashboardLayout'
import Pagination from '@/components/Pagination/Pagination'
import {
  BulkArchiveAction,
  BulkArchiveProductsModal,
} from '@/components/Products/BulkArchiveProductsModal'
import { ProductListItem } from '@/components/Products/ProductListItem'
import { useCatalogs } from '@/hooks/queries/catalogs'
import { useProducts } from '@/hooks/queries/products'
import { useDataTableQueryState } from '@/hooks/useDataTableQueryState'
import { useSelection } from '@/hooks/useSelection'
import { RemovedProducts } from './versions/RemovedTab'
import { useDebouncedCallback } from '@/hooks/utils'
import { getAPIParams } from '@/utils/datatable'
import {
  AddOutlined,
  HiveOutlined,
  SearchFilled as Search,
} from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'
import { List } from '@polar-sh/orbit'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ShadowBoxOnMd } from '@polar-sh/ui/components/atoms/ShadowBox'
import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { parseAsString, parseAsStringLiteral, useQueryStates } from 'nuqs'
import { type MouseEvent, useCallback, useMemo, useState } from 'react'

const showValues = ['all', 'active', 'archived', 'removed'] as const
type ShowValue = (typeof showValues)[number]

const showOptions: Record<'classic' | 'versioned', [ShowValue, string][]> = {
  classic: [
    ['all', 'All'],
    ['active', 'Active'],
    ['archived', 'Archived'],
  ],
  versioned: [
    ['active', 'Current'],
    ['removed', 'Removed'],
  ],
}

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
  const options =
    showOptions[hasCatalogVersioning(org) ? 'versioned' : 'classic']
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

  const onQueryChange = useDebouncedCallback((value: string) => {
    setFilters({ query: value || null })
    resetPage()
  }, 500)

  const products = useProducts(org.id, {
    ...getAPIParams(pagination, sorting),
    query: query ?? undefined,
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

  const toggleProduct =
    (product: schemas['Product']) => (_: boolean, event: MouseEvent) =>
      selection.toggle(product, { shiftKey: event.shiftKey })

  return (
    <DashboardBody>
      <div className="flex flex-col gap-y-8">
        {selection.count > 0 ? (
          <BulkActionBar
            stretch
            count={selection.count}
            pageSelectedCount={selection.pageSelectedCount}
            pageSize={selection.pageSize}
            onPageSelectedChange={selection.setPageSelected}
            onClear={selection.clear}
          >
            <Box alignItems="center" columnGap="s">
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
            </Box>
          </BulkActionBar>
        ) : (
          <div className="flex flex-col gap-6 md:flex-row md:items-center md:justify-between">
            <div className="flex flex-col gap-4 md:flex-row md:items-center">
              <Input
                className="w-full md:max-w-64"
                preSlot={<Search fontSize="small" />}
                placeholder="Search Products"
                defaultValue={query ?? ''}
                onChange={(e) => onQueryChange(e.target.value)}
              />
              <Select value={show} onValueChange={onShowChange}>
                <SelectTrigger className="w-full md:max-w-fit">
                  <SelectValue placeholder="Show archived products" />
                </SelectTrigger>
                <SelectContent>
                  {options.map(([value, label]) => (
                    <SelectItem key={value} value={value}>
                      {label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {show !== 'removed' && (
                <Select
                  value={currentSortingValue}
                  onValueChange={onSortingChange}
                >
                  <SelectTrigger className="w-full md:max-w-fit">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="name">Name A-Z</SelectItem>
                    <SelectItem value="-name">Name Z-A</SelectItem>
                    <SelectItem value="-created_at">Newest</SelectItem>
                    <SelectItem value="created_at">Oldest</SelectItem>
                    <SelectItem value="price_amount">
                      Price: Low to High
                    </SelectItem>
                    <SelectItem value="-price_amount">
                      Price: High to Low
                    </SelectItem>
                  </SelectContent>
                </Select>
              )}
              {show !== 'removed' &&
                (products.data?.pagination.total_count ?? 0) > 20 && (
                  <Select
                    value={pagination.pageSize.toString()}
                    onValueChange={onLimitChange}
                  >
                    <SelectTrigger className="w-full md:max-w-fit">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="20">Show 20</SelectItem>
                      <SelectItem value="50">Show 50</SelectItem>
                      <SelectItem value="100">Show 100</SelectItem>
                    </SelectContent>
                  </Select>
                )}
            </div>
            {!managedAsCode && (
              <Link
                href={`/dashboard/${org.slug}/products/new`}
                className="w-full md:w-fit"
              >
                <Button
                  role="link"
                  wrapperClassNames="gap-x-2 md:w-fit"
                  className="w-full"
                >
                  <AddOutlined className="h-4 w-4" />
                  <span>New Product</span>
                </Button>
              </Link>
            )}
          </div>
        )}
        {show !== 'removed' && (items.length > 0 || !showDraftEmptyState) && (
          <DraftChangesStrip organization={org} resource="products" />
        )}
        {show === 'removed' ? (
          <RemovedProducts organization={org} query={query} />
        ) : items.length > 0 ? (
          <Pagination
            currentPage={pagination.pageIndex + 1}
            pageSize={pagination.pageSize}
            totalCount={products.data?.pagination.total_count || 0}
            currentURL={searchParams}
            onPageChange={onPageChange}
          >
            <List size="small">
              {items.map((product) => (
                <ProductListItem
                  key={product.id}
                  organization={org}
                  product={product}
                  currency={org.default_presentment_currency}
                  checked={selection.isSelected(product)}
                  onCheckedChange={
                    managedAsCode ? undefined : toggleProduct(product)
                  }
                  checkboxVisible={selection.count > 0}
                />
              ))}
            </List>
          </Pagination>
        ) : showDraftEmptyState ? (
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
                <Text color="muted">Publish the draft to make them live.</Text>
              </Box>
              <Link href={versionsHref(org, draft)}>
                <Button role="link" variant="secondary">
                  Review draft
                </Button>
              </Link>
            </Box>
          </ShadowBoxOnMd>
        ) : (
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
