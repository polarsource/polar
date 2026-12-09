'use client'

import { DiscountEntityLink } from '@/components/Discounts/DiscountEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import {
  CondensedTable,
  CondensedTableHeader,
  CondensedTableSkeleton,
  useCondensedTable,
  type CondensedTableColumn,
} from '@/components/Shared/CondensedTable'
import { type DataTableSortingState } from '@/utils/datatable'
import { useInViewport } from '@/hooks/utils'
import { schemas } from '@polar-sh/client'
import { Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type OnChangeFn } from '@tanstack/react-table'
import { format } from 'date-fns'
import { useEffect } from 'react'
import { FOOTER_HEIGHT } from './Gantt/scale'
import { SubscriptionStatusIcon } from './SubscriptionStatusIcon'
import { StatusTooltip } from '@/components/Shared/StatusIcon'
import {
  formatSubscriptionPrice,
  getSubscriptionStatusDescription,
  getSubscriptionStatusLabel,
} from './utils'

type Subscription = schemas['Subscription']

const formatDate = (date: string) => format(new Date(date), 'MMM d, yyyy')

const getCustomerLabel = ({ customer }: Subscription) =>
  customer.name || customer.email || '—'

const RENEWING_STATUSES = new Set<Subscription['status']>([
  'active',
  'trialing',
  'past_due',
])

// What is still to come for the subscription. Null once nothing is: it has
// ended, or sits in a state with no date set to leave it.
const getNextStep = (subscription: Subscription): string | null => {
  const { status, current_period_end: periodEnd } = subscription
  if (subscription.ended_at) return null
  if (subscription.ends_at) return `Ends ${formatDate(subscription.ends_at)}`
  if (status === 'paused') {
    return subscription.resumes_at
      ? `Resumes ${formatDate(subscription.resumes_at)}`
      : null
  }
  if (!RENEWING_STATUSES.has(status)) return null
  if (subscription.pause_at_period_end) return `Pauses ${formatDate(periodEnd)}`
  if (status === 'trialing') return `Trial ends ${formatDate(periodEnd)}`
  return `Renews ${formatDate(periodEnd)}`
}

const StatusCell = ({ subscription }: { subscription: Subscription }) => (
  <StatusTooltip description={getSubscriptionStatusDescription(subscription)}>
    <Box alignItems="center" gap="s" minWidth={0}>
      <SubscriptionStatusIcon subscription={subscription} />
      <Text lineClamp={1}>{getSubscriptionStatusLabel(subscription)}</Text>
    </Box>
  </StatusTooltip>
)

const ProductCell = ({
  subscription,
  organization,
}: {
  subscription: Subscription
  organization: schemas['Organization']
}) => (
  <ProductEntityLink
    organization={organization}
    product={subscription.product}
    filterable
  />
)

const EMPTY: Subscription[] = []

// Each id is the key the list endpoint sorts by.
const getColumns = (
  organization: schemas['Organization'],
): CondensedTableColumn<Subscription>[] => [
  {
    id: 'customer',
    accessorFn: getCustomerLabel,
    header: 'Customer',
    meta: {
      grow: 2,
      minWidth: 120,
      skeleton: [140, 180, 120, 200, 160, 110, 190, 150, 130, 170],
    },
    cell: ({ row }) => (
      <CustomerEntityLink
        organization={organization}
        customer={row.original.customer}
        filterable
      />
    ),
  },
  {
    accessorKey: 'started_at',
    header: 'Started',
    sortDescFirst: true,
    meta: { width: 172, skeleton: [120] },
    cell: ({ row: { original: subscription } }) =>
      subscription.started_at ? (
        <EventTimestamp
          timestamp={subscription.started_at}
          format="datetime"
          focusable={false}
        />
      ) : (
        <Text color="text-secondary">—</Text>
      ),
  },
  {
    id: 'product',
    accessorFn: ({ product }) => product.name,
    header: 'Product',
    meta: { minWidth: 72, skeleton: [90, 70, 100, 80, 60] },
    cell: ({ row }) => (
      <ProductCell subscription={row.original} organization={organization} />
    ),
  },
  {
    accessorKey: 'status',
    header: 'Status',
    meta: { width: 104, skeleton: [64, 56, 72] },
    cell: ({ row }) => <StatusCell subscription={row.original} />,
  },
  {
    id: 'discount',
    accessorFn: ({ discount }) => discount?.name ?? '',
    header: 'Discount',
    cell: ({ row: { original: subscription } }) =>
      subscription.discount && (
        <DiscountEntityLink
          discount={subscription.discount}
          filterable
          organization={organization}
        />
      ),
  },
  {
    accessorKey: 'current_period_end',
    header: 'Next',
    sortDescFirst: false,
    meta: { width: 152, skeleton: [130, 110, 140] },
    cell: ({ row }) => (
      <Text
        color="text-secondary"
        fontVariantNumeric="tabular-nums"
        lineClamp={1}
      >
        {getNextStep(row.original)}
      </Text>
    ),
  },
]

const CompactRow = ({ subscription }: { subscription: Subscription }) => (
  <>
    <Box alignItems="center" justifyContent="between" gap="m">
      <Box minWidth={0}>
        <Text lineClamp={1}>{getCustomerLabel(subscription)}</Text>
      </Box>
      <Box flexShrink={0}>
        <Text fontVariantNumeric="tabular-nums">
          {formatSubscriptionPrice(subscription)}
        </Text>
      </Box>
    </Box>
    <Text fontSize={1} lineHeight="snug" color="text-secondary" lineClamp={1}>
      {[
        subscription.product.name,
        getSubscriptionStatusLabel(subscription),
        getNextStep(subscription),
      ]
        .filter(Boolean)
        .join(' · ')}
    </Text>
  </>
)

interface SubscriptionsTableProps {
  organization: schemas['Organization']
  subscriptions: Subscription[] | undefined
  sorting: DataTableSortingState
  onSortingChange: OnChangeFn<DataTableSortingState>
  selectedId: string | null
  onSelect: (id: string | null) => void
  footerLabel?: string
  isLoadingMore: boolean
  onEndReached: () => void
}

export const SubscriptionsTable = ({
  organization,
  subscriptions,
  sorting,
  onSortingChange,
  selectedId,
  onSelect,
  footerLabel,
  isLoadingMore,
  onEndReached,
}: SubscriptionsTableProps) => {
  const table = useCondensedTable({
    columns: getColumns(organization),
    rows: subscriptions ?? EMPTY,
    getRowId: (subscription) => subscription.id,
    sorting,
    onSortingChange,
  })
  const { ref: endRef, inViewport: isEndVisible } =
    useInViewport<HTMLDivElement>()
  useEffect(() => {
    if (isEndVisible && !isLoadingMore) {
      onEndReached()
    }
  }, [isEndVisible, isLoadingMore, onEndReached])

  return (
    <Box flexDirection="column" flexGrow={1} minHeight={0}>
      <CondensedTableHeader table={table} inset="l" compact />
      <Box flexDirection="column" flexGrow={1} minHeight={0} overflowY="auto">
        {subscriptions === undefined ? (
          <CondensedTableSkeleton table={table} inset="l" compact />
        ) : subscriptions.length === 0 ? (
          <Box px="l" py="l">
            <Text color="text-secondary">No subscriptions found</Text>
          </Box>
        ) : (
          <CondensedTable
            table={table}
            selectedId={selectedId}
            onSelect={onSelect}
            onClose={() => onSelect(null)}
            renderCompact={(subscription) => (
              <CompactRow subscription={subscription} />
            )}
            inset="l"
          />
        )}
        <div ref={endRef} />
        {isLoadingMore && (
          <Box justifyContent="center" paddingVertical="l">
            <Spinner />
          </Box>
        )}
      </Box>
      <Box
        flexShrink={0}
        height={FOOTER_HEIGHT}
        alignItems="center"
        px="l"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        {footerLabel && (
          <Text
            color="text-secondary"
            lineClamp={1}
            fontVariantNumeric="tabular-nums"
          >
            {footerLabel}
          </Text>
        )}
      </Box>
    </Box>
  )
}
