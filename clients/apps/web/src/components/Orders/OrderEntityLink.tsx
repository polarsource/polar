'use client'

import { OrderStatus } from '@/components/Orders/OrderStatus'
import { EntityLink } from '@/components/Shared/EntityLink'
import { type EntityMenuAction } from '@/components/Shared/EntityLinkMenu'
import {
  EntityPreview,
  EntityPreviewRow,
  EntityPreviewSection,
  EntityPreviewTitle,
} from '@/components/Shared/EntityPreview'
import { useOrder } from '@/hooks/queries/orders'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { format } from 'date-fns'

const getOrderLabel = (order: schemas['Order'] | undefined) =>
  order?.invoice_number ?? 'Order'

const OrderPreview = ({
  order,
  isLoading,
  isError,
}: {
  order: schemas['Order'] | undefined
  isLoading: boolean
  isError: boolean
}) => (
  <EntityPreview isLoading={isLoading} isError={isError}>
    {order && (
      <>
        <EntityPreviewSection>
          <EntityPreviewTitle
            title={getOrderLabel(order)}
            aside={formatCurrency('accounting')(
              order.total_amount,
              order.currency,
            )}
          />
          <OrderStatus status={order.status} />
        </EntityPreviewSection>
        <EntityPreviewSection divided>
          <EntityPreviewRow label="Customer">
            {order.customer.name || order.customer.email}
          </EntityPreviewRow>
          <EntityPreviewRow label="Created">
            {format(new Date(order.created_at), 'MMM d, yyyy')}
          </EntityPreviewRow>
        </EntityPreviewSection>
      </>
    )}
  </EntityPreview>
)

// An order as a link to its page, named by its invoice number, with a card
// about it and a menu.
export const OrderEntityLink = ({
  organization,
  orderId,
  order: initialOrder,
  menuItems = [],
}: {
  organization: schemas['Organization']
  orderId: string
  // When the order is at hand, it isn't fetched again.
  order?: schemas['Order']
  // Shown ahead of what every order link offers.
  menuItems?: EntityMenuAction[]
}) => {
  const { data: order, isLoading, isError } = useOrder(orderId, initialOrder)
  return (
    <EntityLink
      kind="order"
      href={`/dashboard/${organization.slug}/sales/${orderId}`}
      menuItems={[
        ...menuItems,
        ...(order?.invoice_number
          ? [{ label: 'Copy invoice number', copy: order.invoice_number }]
          : []),
        { label: 'Copy order ID', copy: orderId },
      ]}
      preview={
        <OrderPreview order={order} isLoading={isLoading} isError={isError} />
      }
    >
      {getOrderLabel(order)}
    </EntityLink>
  )
}

// What a billed period's order stands at, once it's loaded.
export const OrderStatusById = ({
  orderId,
  fallback,
}: {
  orderId: string
  fallback: React.ReactNode
}) => {
  const { data: order } = useOrder(orderId)
  return order ? <OrderStatus status={order.status} /> : fallback
}
