'use client'

import { CatalogVersionLabel } from '@/components/Products/CatalogVersionLabel'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import AmountLabel from '@/components/Shared/AmountLabel'
import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import {
  AMOUNT,
  DATE,
  LIMIT,
  SectionTable,
  STATUS,
} from '@/components/Shared/SectionTable'
import { SubscriptionStatusLabel } from '@/components/Subscriptions/utils'
import { useSubscriptions } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { RefreshCw } from '@polar-sh/orbit/icons'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { NextRenewalCell } from './NextRenewalCell'

interface CustomerSubscriptionsTableProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

export const CustomerSubscriptionsTable = ({
  organization,
  customer,
}: CustomerSubscriptionsTableProps) => {
  const router = useRouter()
  const [page, setPage] = useState(1)
  const { data, isLoading, isError } = useSubscriptions(
    customer.organization_id,
    {
      customer_id: customer.id,
      page,
      limit: LIMIT,
      sorting: ['-started_at'],
    },
  )

  return (
    <SectionTable
      title="Subscriptions"
      rows={data?.items ?? []}
      getRowId={(subscription) => subscription.id}
      isLoading={isLoading}
      onSelect={(id) =>
        router.push(`/dashboard/${organization.slug}/sales/subscriptions/${id}`)
      }
      pagination={{
        page,
        totalPages: data?.pagination.max_page ?? page,
        onPageChange: setPage,
      }}
      empty={
        isError ? (
          <CondensedTableEmpty
            icon={RefreshCw}
            title="Subscriptions failed to load"
          />
        ) : (
          <CondensedTableEmpty
            icon={RefreshCw}
            title="No subscriptions yet"
            description="They show up once this customer subscribes to a product."
          />
        )
      }
      columns={[
        {
          id: 'product',
          header: 'Product',
          meta: { grow: 1, minWidth: 130, skeleton: [120, 90] },
          cell: ({ row: { original } }) => (
            <>
              <ProductEntityLink
                organization={organization}
                product={original.product}
              />
              <CatalogVersionLabel
                organization={organization}
                version={original.product}
              />
            </>
          ),
        },
        {
          id: 'status',
          header: 'Status',
          meta: { ...STATUS, width: 156, skeleton: [64, 56] },
          cell: ({ row }) => (
            <SubscriptionStatusLabel
              className="text-sm"
              subscription={row.original}
            />
          ),
        },
        {
          id: 'renewal',
          header: 'Next renewal',
          meta: { ...DATE, skeleton: [88] },
          cell: ({ row }) => (
            <NextRenewalCell
              organization={organization}
              subscription={row.original}
            />
          ),
        },
        {
          id: 'amount',
          header: 'Amount',
          meta: { ...AMOUNT, skeleton: [56] },
          cell: ({ row: { original } }) =>
            original.amount && original.currency ? (
              <Text as="div" tabularNums>
                <AmountLabel
                  amount={original.amount}
                  currency={original.currency}
                  interval={original.recurring_interval}
                  intervalCount={original.recurring_interval_count}
                />
              </Text>
            ) : (
              <Text color="muted">—</Text>
            ),
        },
      ]}
    />
  )
}
