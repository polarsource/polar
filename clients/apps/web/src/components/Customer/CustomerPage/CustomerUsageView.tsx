'use client'

import { AddCreditsModal } from '@/components/Customer/AddCredits/AddCreditsModal'
import { CustomerMeterEntityLink } from '@/components/Customer/CustomerMeter/CustomerMeterEntityLink'
import { getOverage } from '@/components/Customer/CustomerMeter/overage'
import { getUnitLabel } from '@/components/Meter/meterDefinition'
import { MeterQuantity } from '@/components/Meter/MeterQuantity'
import { MeterSectionHeader } from '@/components/Meter/MeterSectionHeader'
import { MeterUsageChart } from '@/components/Meter/MeterUsageChart'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import {
  CondensedTable,
  type CondensedTableColumn,
  type CondensedTableColumnMeta,
  CondensedTableEmpty,
  CondensedTableHeader,
  CondensedTableSkeleton,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import { useHasPermission } from '@/hooks/permissions'
import { useInfiniteCustomerMeters } from '@/hooks/queries/customerMeters'
import { useSubscriptions } from '@/hooks/queries/subscriptions'
import { isMeteredPrice, type MeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { InlineModal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Gauge } from '@polar-sh/orbit/icons'
import { parseAsString, useQueryState } from 'nuqs'
import { useEffect, useState } from 'react'

type Row = schemas['CustomerMeter'] & {
  subscription: schemas['Subscription'] | null
  unitPrice: MeteredPrice | null
}

const QUANTITY: CondensedTableColumnMeta = {
  width: 112,
  align: 'end',
  skeleton: [56, 40],
}

const columns = (
  organization: schemas['Organization'],
  onCredit?: (meterId: string) => void,
): CondensedTableColumn<Row>[] => [
  {
    id: 'meter',
    header: 'Meter',
    meta: { grow: 2, minWidth: 160, skeleton: [140, 120, 160] },
    cell: ({ row }) => (
      <CustomerMeterEntityLink
        organization={organization}
        customerMeter={row.original}
        meter={row.original.meter}
        hideCustomer
        onAddCredits={
          onCredit ? () => onCredit(row.original.meter_id) : undefined
        }
      />
    ),
  },
  {
    id: 'plan',
    header: 'Plan',
    meta: { grow: 1, minWidth: 120, skeleton: [96, 80] },
    cell: ({ row }) =>
      row.original.subscription ? (
        <ProductEntityLink
          organization={organization}
          product={row.original.subscription.product}
        />
      ) : (
        <Text color="muted">—</Text>
      ),
  },
  {
    id: 'consumed_units',
    header: 'Consumed',
    meta: QUANTITY,
    cell: ({ row }) => (
      <MeterQuantity
        value={row.original.consumed_units}
        unit={getUnitLabel(row.original.meter)}
      />
    ),
  },
  {
    id: 'credited_units',
    header: 'Credited',
    meta: QUANTITY,
    cell: ({ row }) => (
      <MeterQuantity
        value={row.original.credited_units}
        unit={getUnitLabel(row.original.meter)}
      />
    ),
  },
  {
    id: 'balance',
    header: 'Balance',
    meta: QUANTITY,
    // Without credits, the balance only mirrors what was consumed.
    cell: ({ row }) =>
      row.original.credited_units > 0 ? (
        <MeterQuantity
          value={row.original.balance}
          unit={getUnitLabel(row.original.meter)}
          danger={row.original.balance < 0}
        />
      ) : (
        <Text color="muted">—</Text>
      ),
  },
  {
    id: 'overage',
    header: 'Overage',
    meta: QUANTITY,
    // Only usage past the credits is overage; without credits it's all billed.
    cell: ({ row }) => {
      const overage =
        row.original.credited_units > 0
          ? getOverage(row.original.balance, row.original.unitPrice)
          : null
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

// The customer's usage across meters: one meter's chart, picked from the
// table of every meter they used, with what goes over their credits.
export const CustomerUsageView = ({
  customer,
  organization,
}: {
  customer: schemas['Customer']
  organization: schemas['Organization']
}) => {
  const canCredit = useHasPermission(organization.id, 'customers:manage')
  const [creditMeterId, setCreditMeterId] = useState<string | null>(null)
  const [selectedMeterId, setSelectedMeterId] = useQueryState(
    'meter',
    parseAsString,
  )
  const { data, isLoading, hasNextPage, isFetchingNextPage, fetchNextPage } =
    useInfiniteCustomerMeters(organization.id, {
      customer_id: customer.id,
      sorting: ['meter_name'],
      limit: 100,
    })
  // Every meter, so the table and the chart's pick are complete.
  useEffect(() => {
    if (hasNextPage && !isFetchingNextPage) fetchNextPage()
  }, [hasNextPage, isFetchingNextPage, fetchNextPage])
  const { data: subscriptions } = useSubscriptions(organization.id, {
    customer_id: customer.id,
    active: true,
    limit: 100,
  })

  const customerMeters = data?.pages.flatMap((page) => page.items) ?? []
  const rows: Row[] = customerMeters.map((customerMeter) => {
    const subscription =
      subscriptions?.items.find((item) =>
        item.meters.some((m) => m.meter_id === customerMeter.meter_id),
      ) ?? null
    const unitPrice =
      subscription?.product.prices.find(
        (price): price is MeteredPrice =>
          isMeteredPrice(price) && price.meter_id === customerMeter.meter_id,
      ) ?? null
    return { ...customerMeter, subscription, unitPrice }
  })
  const selected =
    rows.find((row) => row.meter_id === selectedMeterId) ??
    rows.find((row) => row.consumed_units > 0) ??
    rows[0]

  const table = useCondensedTable({
    columns: columns(organization, canCredit ? setCreditMeterId : undefined),
    rows,
    getRowId: (row) => row.meter_id,
  })

  return (
    <Box flexDirection="column" rowGap="3xl">
      {selected && (
        <Box flexDirection="column" rowGap="m">
          <MeterSectionHeader title={selected.meter.name} />
          <MeterUsageChart meter={selected.meter} customerId={customer.id} />
        </Box>
      )}
      <Box flexDirection="column" rowGap="m">
        <MeterSectionHeader title="Meters" />
        <Box flexDirection="column">
          {(isLoading || rows.length > 0) && (
            <CondensedTableHeader table={table} inset="m" />
          )}
          {isLoading ? (
            <CondensedTableSkeleton table={table} inset="m" />
          ) : rows.length === 0 ? (
            <CondensedTableEmpty
              icon={Gauge}
              title="No usage yet"
              description="Meters show up once this customer sends events they count."
            />
          ) : (
            <CondensedTable
              table={table}
              inset="m"
              selectedId={selected?.meter_id ?? null}
              onSelect={setSelectedMeterId}
              navigable={false}
              renderCompact={(row) => (
                <Box justifyContent="between" gap="m">
                  <Box minWidth={0}>
                    <Text truncate>{row.meter.name}</Text>
                  </Box>
                  <MeterQuantity
                    value={row.consumed_units}
                    unit={getUnitLabel(row.meter)}
                  />
                </Box>
              )}
            />
          )}
        </Box>
      </Box>
      {creditMeterId && (
        <InlineModal
          isShown
          hide={() => setCreditMeterId(null)}
          modalContent={
            <AddCreditsModal
              organization={organization}
              customer={customer}
              meterId={creditMeterId}
              onClose={() => setCreditMeterId(null)}
            />
          }
        />
      )}
    </Box>
  )
}
