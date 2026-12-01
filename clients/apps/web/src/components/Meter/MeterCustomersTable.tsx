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
import { useInViewport } from '@/hooks/utils'
import {
  DataTableSortingState,
  sortingStateToQueryParam,
} from '@/utils/datatable'
import { schemas } from '@polar-sh/client'
import {
  InlineModal,
  Spinner,
  Text,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useEffect, useState } from 'react'
import { formatQuantity, getUnitLabel } from './meterDefinition'
import { MeterSectionHeader } from './MeterSectionHeader'

const PREVIEW_SIZE = 5
const PAGE_SIZE = 50

type CustomerMeter = schemas['CustomerMeter']

// Billions and up read compact, so a number always fits its column whole.
// The exact amount, with its unit, is always a hover away.
const COMPACT_FROM = 1_000_000_000

const Quantity = ({
  value,
  unit,
  danger = false,
}: {
  value: number
  unit: string
  danger?: boolean
}) => (
  <Tooltip delayDuration={300}>
    <TooltipTrigger asChild>
      <span tabIndex={0}>
        <Text tabularNums wrap="nowrap" color={danger ? 'danger' : 'default'}>
          {formatQuantity(value, { compact: Math.abs(value) >= COMPACT_FROM })}
        </Text>
      </span>
    </TooltipTrigger>
    <TooltipContent side="top">
      <Text tabularNums>
        {formatQuantity(value)} {unit}
      </Text>
    </TooltipContent>
  </Tooltip>
)

const columns = (
  organization: schemas['Organization'],
  meter: schemas['Meter'],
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
      <Quantity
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
      <Quantity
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
        <Quantity
          value={row.original.balance}
          unit={getUnitLabel(meter)}
          danger={row.original.balance < 0}
        />
      ) : (
        <Text color="muted">—</Text>
      ),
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
                <Quantity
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
