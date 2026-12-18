import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import { SubscriptionStatusLabel } from '@/components/Subscriptions/utils'
import { useSubscriptions } from '@/hooks/queries/subscriptions'
import { Text } from '@polar-sh/orbit'
import { RefreshCw } from '@polar-sh/orbit/icons'
import { type ProductPageProps, salesHref } from './productData'
import {
  DATE,
  END,
  LIMIT,
  ProductSectionTable,
  STATUS,
  viewAll,
} from './ProductSectionTable'

export const ProductSubscriptions = ({
  organization,
  product,
}: ProductPageProps) => {
  const { data, isLoading, isError } = useSubscriptions(organization.id, {
    product_id: product.id,
    active: true,
    limit: LIMIT,
  })
  const rows = data?.items ?? []
  return (
    <ProductSectionTable
      title="Active subscriptions"
      viewAll={viewAll(
        data?.pagination.total_count,
        rows.length,
        salesHref(organization, product, 'sales/subscriptions'),
      )}
      rows={rows}
      getRowId={(subscription) => subscription.id}
      isLoading={isLoading}
      empty={
        isError ? (
          <CondensedTableEmpty
            icon={RefreshCw}
            title="Subscriptions failed to load"
          />
        ) : (
          <CondensedTableEmpty
            icon={RefreshCw}
            title="No active subscriptions"
            description="Customers show up once they subscribe to this product."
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
          id: 'status',
          header: 'Status',
          meta: { ...STATUS, skeleton: [64, 56] },
          cell: ({ row }) => (
            <SubscriptionStatusLabel subscription={row.original} />
          ),
        },
        {
          id: 'started',
          header: 'Started',
          meta: { ...DATE, skeleton: [88] },
          cell: ({ row: { original: subscription } }) =>
            subscription.started_at ? (
              <EventTimestamp
                timestamp={subscription.started_at}
                focusable={false}
              />
            ) : (
              <Text color="muted">—</Text>
            ),
        },
        {
          id: 'renews',
          header: 'Renews',
          meta: { ...END, skeleton: [88] },
          cell: ({ row: { original: subscription } }) =>
            subscription.current_period_end &&
            !subscription.cancel_at_period_end &&
            !subscription.pause_at_period_end ? (
              <EventTimestamp
                timestamp={subscription.current_period_end}
                focusable={false}
                align="end"
              />
            ) : (
              <Text color="muted">—</Text>
            ),
        },
      ]}
    />
  )
}
