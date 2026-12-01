'use client'

import { Users } from '@polar-sh/orbit/icons'
import { AddCreditsModal } from '@/components/Customer/AddCredits/AddCreditsModal'
import { CustomerMeterEntityLink } from '@/components/Customer/CustomerMeter/CustomerMeterEntityLink'
import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import {
  CondensedTable,
  type CondensedTableColumn,
  CondensedTableEmpty,
  CondensedTableHeader,
  CondensedTableSkeleton,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import { useHasPermission } from '@/hooks/permissions'
import { useInfiniteCustomerMeters } from '@/hooks/queries/customerMeters'
import { useSubscriptions } from '@/hooks/queries/subscriptions'
import { isMeteredPrice, type MeteredPrice } from '@/utils/product'
import { formatCurrency } from '@polar-sh/currency'
import { getOverage } from '@/components/Customer/CustomerMeter/overage'
import { useInViewport } from '@/hooks/utils'
import {
  DataTableSortingState,
  sortingStateToQueryParam,
} from '@/utils/datatable'
import { schemas } from '@polar-sh/client'
import { InlineModal, Spinner, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useEffect, useState } from 'react'
import { getUnitLabel } from './meterDefinition'
import { MeterQuantity } from './MeterQuantity'
import { MeterSectionHeader } from './MeterSectionHeader'

const PREVIEW_SIZE = 5
const PAGE_SIZE = 50

type CustomerMeter = schemas['CustomerMeter']

const columns = (
  organization: schemas['Organization'],
  meter: schemas['Meter'],
  // What each customer pays per unit on the meter, by customer ID.
  prices: Map<string, MeteredPrice>,
  // Given to members who can manage customers.
  onCredit?: (customer: schemas['Customer']) => void,
): CondensedTableColumn<CustomerMeter>[] => [
  {
    id: 'customer_name',
    accessorFn: (row) => row.customer.name ?? row.customer.email,
    header: 'Customer',
    meta: { grow: 1, minWidth: 120, skeleton: [120, 96, 140] },
    cell: ({ row }) => (
      <CustomerEntityLink
        organization={organization}
        customer={row.original.customer}
      />
    ),
  },
  {
    id: 'customer_meter',
    header: 'Customer meter',
    meta: { grow: 2, minWidth: 160, skeleton: [160, 140, 180] },
    cell: ({ row }) => (
      <CustomerMeterEntityLink
        organization={organization}
        customerMeter={row.original}
        meter={meter}
        hideCustomer
        onAddCredits={
          onCredit ? () => onCredit(row.original.customer) : undefined
        }
      />
    ),
  },
  {
    id: 'consumed_units',
    accessorKey: 'consumed_units',
    header: 'Consumed',
    meta: { width: 112, align: 'end', skeleton: [56, 40] },
    cell: ({ row }) => (
      <MeterQuantity
        value={row.original.consumed_units}
        unit={getUnitLabel(meter)}
      />
    ),
  },
  {
    id: 'credited_units',
    accessorKey: 'credited_units',
    header: 'Credited',
    meta: { width: 112, align: 'end', skeleton: [48, 32] },
    cell: ({ row }) => (
      <MeterQuantity
        value={row.original.credited_units}
        unit={getUnitLabel(meter)}
      />
    ),
  },
  {
    id: 'balance',
    accessorKey: 'balance',
    header: 'Balance',
    meta: { width: 112, align: 'end', skeleton: [56, 48] },
    // Without credits, the balance only mirrors what was consumed.
    cell: ({ row }) =>
      row.original.credited_units > 0 ? (
        <MeterQuantity
          value={row.original.balance}
          unit={getUnitLabel(meter)}
          danger={row.original.balance < 0}
        />
      ) : (
        <Text color="muted">—</Text>
      ),
  },
  {
    id: 'overage',
    header: 'Overage',
    meta: { width: 112, align: 'end', skeleton: [48, 40] },
    cell: ({ row }) => {
      const overage = getOverage(
        row.original.balance,
        prices.get(row.original.customer_id) ?? null,
      )
      return overage ? (
        <Text tabularNums wrap="nowrap">
          {formatCurrency('compact')(overage.amount, overage.currency)}
        </Text>
      ) : (
        <Text color="muted">—</Text>
      )
    },
  },
]

// The customers using the meter, heaviest first.
export const MeterCustomersTable = ({
  organization,
  meter,
  preview = false,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
  // A few of the heaviest users, with a way to the rest, in place of all.
  preview?: boolean
}) => {
  const [sorting, setSorting] = useState<DataTableSortingState>([
    { id: 'consumed_units', desc: true },
  ])
  const canCredit = useHasPermission(organization.id, 'customers:manage')
  const [creditCustomer, setCreditCustomer] = useState<
    schemas['Customer'] | null
  >(null)
  const { data, isLoading, hasNextPage, fetchNextPage, isFetchingNextPage } =
    useInfiniteCustomerMeters(organization.id, {
      meter_id: meter.id,
      limit: preview ? PREVIEW_SIZE : PAGE_SIZE,
      sorting:
        sortingStateToQueryParam<schemas['CustomerMeterSortProperty']>(sorting),
    })
  const rows = [
    ...new Map(
      (data?.pages ?? [])
        .flatMap((page) => page.items)
        .map((item) => [item.id, item]),
    ).values(),
  ]
  const total = data?.pages[0]?.pagination.total_count
  // The price each customer's active subscription bills the meter at, to
  // cost what goes over their credits.
  const { data: subscriptions } = useSubscriptions(organization.id, {
    customer_id: rows.map((row) => row.customer_id),
    active: true,
    limit: 100,
  })
  const prices = new Map<string, MeteredPrice>()
  for (const subscription of subscriptions?.items ?? []) {
    const price = subscription.product.prices.find(
      (price): price is MeteredPrice =>
        isMeteredPrice(price) && price.meter_id === meter.id,
    )
    if (price && !prices.has(subscription.customer_id)) {
      prices.set(subscription.customer_id, price)
    }
  }
  const { ref: endRef, inViewport: isEndVisible } =
    useInViewport<HTMLDivElement>()
  useEffect(() => {
    if (!preview && isEndVisible && hasNextPage && !isFetchingNextPage) {
      fetchNextPage()
    }
  }, [preview, isEndVisible, hasNextPage, isFetchingNextPage, fetchNextPage])
  const table = useCondensedTable({
    columns: columns(
      organization,
      meter,
      prices,
      canCredit ? setCreditCustomer : undefined,
    ),
    rows,
    getRowId: (row) => row.id,
    sorting,
    onSortingChange: setSorting,
  })

  return (
    <Box flexDirection="column" rowGap="m">
      <MeterSectionHeader
        title={preview ? 'Top customers' : undefined}
        viewAll={
          preview && total !== undefined && total > rows.length
            ? {
                href: `/dashboard/${organization.slug}/products/meters/${meter.id}/customers`,
                label: `View all ${total.toLocaleString('en-US')}`,
              }
            : undefined
        }
        aside={
          !preview && total !== undefined ? (
            <Text color="muted" tabularNums>
              {total.toLocaleString('en-US')}{' '}
              {total === 1 ? 'customer' : 'customers'}
            </Text>
          ) : undefined
        }
      />
      <Box flexDirection="column">
        {(isLoading || rows.length > 0) && (
          <CondensedTableHeader table={table} inset="m" />
        )}
        {isLoading ? (
          <CondensedTableSkeleton table={table} inset="m" />
        ) : rows.length === 0 ? (
          <CondensedTableEmpty
            icon={Users}
            title="No customers yet"
            description="Customers show up once they send events this meter counts."
          />
        ) : (
          <CondensedTable
            table={table}
            inset="m"
            navigable={false}
            renderCompact={(row) => (
              <Box justifyContent="between" gap="m">
                <CustomerEntityLink
                  organization={organization}
                  customer={row.customer}
                />
                <MeterQuantity
                  value={row.consumed_units}
                  unit={getUnitLabel(meter)}
                />
              </Box>
            )}
          />
        )}
      </Box>
      {!preview && hasNextPage && (
        <div ref={endRef}>
          <Box justifyContent="center" paddingVertical="l">
            {isFetchingNextPage && <Spinner />}
          </Box>
        </div>
      )}
      {creditCustomer && (
        <InlineModal
          isShown
          hide={() => setCreditCustomer(null)}
          modalContent={
            <AddCreditsModal
              organization={organization}
              customer={creditCustomer}
              meterId={meter.id}
              onClose={() => setCreditCustomer(null)}
            />
          }
        />
      )}
    </Box>
  )
}
