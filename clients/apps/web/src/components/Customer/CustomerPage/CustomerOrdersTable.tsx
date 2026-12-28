'use client'

import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { OrderStatus } from '@/components/Orders/OrderStatus'
import { CatalogVersionLabel } from '@/components/Products/CatalogVersionLabel'
import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import { EntityLink } from '@/components/Shared/EntityLink'
import {
  AMOUNT,
  DATE,
  LIMIT,
  SectionTable,
  STATUS,
} from '@/components/Shared/SectionTable'
import { useOrders } from '@/hooks/queries/orders'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { FileText } from '@polar-sh/orbit/icons'
import { useRouter } from 'next/navigation'
import { useState } from 'react'

interface CustomerOrdersTableProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

export const CustomerOrdersTable = ({
  organization,
  customer,
}: CustomerOrdersTableProps) => {
  const router = useRouter()
  const [page, setPage] = useState(1)
  const { data, isLoading, isError } = useOrders(customer.organization_id, {
    customer_id: customer.id,
    page,
    limit: LIMIT,
    sorting: ['-created_at'],
  })
  const orderHref = (id: string) =>
    `/dashboard/${organization.slug}/sales/${id}`

  return (
    <SectionTable
      title="Orders"
      rows={data?.items ?? []}
      getRowId={(order) => order.id}
      isLoading={isLoading}
      onSelect={(id) => router.push(orderHref(id))}
      pagination={{
        page,
        totalPages: data?.pagination.max_page ?? page,
        onPageChange: setPage,
      }}
      empty={
        isError ? (
          <CondensedTableEmpty icon={FileText} title="Orders failed to load" />
        ) : (
          <CondensedTableEmpty
            icon={FileText}
            title="No orders yet"
            description="They show up once this customer buys something."
          />
        )
      }
      columns={[
        {
          id: 'order',
          header: 'Order',
          meta: { grow: 1, minWidth: 150, skeleton: [180, 150] },
          cell: ({ row: { original } }) => (
            <>
              <EntityLink
                kind="order"
                href={orderHref(original.id)}
                secondary={original.invoice_number ?? undefined}
                menuItems={[
                  ...(original.invoice_number
                    ? [
                        {
                          label: 'Copy invoice number',
                          copy: original.invoice_number,
                        },
                      ]
                    : []),
                  { label: 'Copy order ID', copy: original.id },
                ]}
              >
                {original.description}
              </EntityLink>
              {original.product && (
                <CatalogVersionLabel
                  organization={organization}
                  version={original.product}
                />
              )}
            </>
          ),
        },
        {
          id: 'status',
          header: 'Status',
          meta: { ...STATUS, width: 156, skeleton: [56, 72] },
          cell: ({ row }) => <OrderStatus status={row.original.status} />,
        },
        {
          id: 'date',
          header: 'Date',
          meta: { ...DATE, skeleton: [88] },
          cell: ({ row }) => (
            <EventTimestamp
              timestamp={row.original.created_at}
              focusable={false}
            />
          ),
        },
        {
          id: 'amount',
          header: 'Amount',
          meta: { ...AMOUNT, skeleton: [48, 40] },
          cell: ({ row: { original } }) => (
            <Text tabularNums>
              {formatCurrency('compact')(
                original.net_amount,
                original.currency,
              )}
            </Text>
          ),
        },
      ]}
    />
  )
}
