import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { OrderEntityLink } from '@/components/Orders/OrderEntityLink'
import { OrderStatus } from '@/components/Orders/OrderStatus'
import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import { useOrders } from '@/hooks/queries/orders'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { FileText } from '@polar-sh/orbit/icons'
import { type ProductPageProps, salesHref } from './productData'
import {
  DATE,
  END,
  LIMIT,
  ProductSectionTable,
  STATUS,
  viewAll,
} from './ProductSectionTable'

export const ProductOrders = ({ organization, product }: ProductPageProps) => {
  const { data, isLoading, isError } = useOrders(organization.id, {
    product_id: product.id,
    limit: LIMIT,
  })
  const rows = data?.items ?? []
  return (
    <ProductSectionTable
      title="Recent orders"
      viewAll={viewAll(
        data?.pagination.total_count,
        rows.length,
        salesHref(organization, product, 'sales'),
      )}
      rows={rows}
      getRowId={(order) => order.id}
      isLoading={isLoading}
      empty={
        isError ? (
          <CondensedTableEmpty icon={FileText} title="Orders failed to load" />
        ) : (
          <CondensedTableEmpty
            icon={FileText}
            title="No orders yet"
            description="Orders show up once a customer pays for this product."
          />
        )
      }
      columns={[
        {
          id: 'customer',
          header: 'Customer',
          meta: { grow: 1, minWidth: 120, skeleton: [140, 110, 160] },
          cell: ({ row }) => (
            <CustomerEntityLink
              organization={organization}
              customer={row.original.customer}
            />
          ),
        },
        {
          id: 'order',
          header: 'Order',
          meta: { grow: 1, minWidth: 120, skeleton: [96, 110] },
          cell: ({ row }) => (
            <OrderEntityLink
              organization={organization}
              orderId={row.original.id}
              order={row.original}
            />
          ),
        },
        {
          id: 'status',
          header: 'Status',
          meta: { ...STATUS, skeleton: [56, 72] },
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
          meta: { ...END, skeleton: [48, 40] },
          cell: ({ row: { original: order } }) => (
            <Text tabularNums>
              {formatCurrency('compact')(order.net_amount, order.currency)}
            </Text>
          ),
        },
      ]}
    />
  )
}
