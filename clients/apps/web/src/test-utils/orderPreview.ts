import type { schemas } from '@polar-sh/client'

export const createOrderPreviewItem = (
  item: Partial<schemas['OrderPreviewItem']> = {},
): schemas['OrderPreviewItem'] => ({
  label: 'Item',
  amount: 0,
  tax_amount: 0,
  proration: false,
  type: 'recurring',
  product_price_id: null,
  start_timestamp: null,
  end_timestamp: null,
  ...item,
})

export const createOrderPreview = (
  order: Partial<schemas['OrderPreview']> = {},
): schemas['OrderPreview'] => {
  const items = order.items ?? []
  const subtotal = items.reduce((sum, item) => sum + item.amount, 0)
  return {
    billing_reason: 'subscription_cycle',
    billed_at: '2026-10-27T00:00:00Z',
    currency: 'usd',
    subtotal_amount: subtotal,
    discount_amount: 0,
    net_amount: subtotal,
    tax_amount: 0,
    total_amount: subtotal,
    applied_balance_amount: 0,
    due_amount: subtotal,
    customer_id: 'customer-1',
    subscription_id: 'subscription-1',
    product_id: 'product-1',
    discount_id: null,
    ...order,
    items,
  }
}

export const createOrderPreviewResponse = (
  response: Partial<schemas['OrderPreviewResponse']> = {},
): schemas['OrderPreviewResponse'] => ({
  immediate_order: null,
  upcoming_orders: [],
  voided_orders: [],
  proration_behavior: null,
  ...response,
})
