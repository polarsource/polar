import { isMeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'

type OrderPreview = schemas['OrderPreview']
type OrderPreviewItem = schemas['OrderPreviewItem']

type PreviewResponse = Pick<
  schemas['OrderPreviewResponse'] | schemas['CustomerOrderPreviewResponse'],
  'immediate_order' | 'upcoming_orders' | 'proration_behavior'
> & { voided_orders: Pick<schemas['Order'], 'due_amount'>[] }

export type OrderPreviewItemKind = 'recurring' | 'metered' | 'proration'

// Items carry only their price, so the subscription's prices tell a metered
// charge from a recurring one. A price the subscription no longer lists, such
// as the next product's, is recurring: usage is billed on the current prices.
export const classifyItem = (
  item: OrderPreviewItem,
  prices: schemas['ProductPrice'][],
): OrderPreviewItemKind => {
  if (item.proration) return 'proration'
  const price = prices.find(({ id }) => id === item.product_price_id)
  return price && isMeteredPrice(price) ? 'metered' : 'recurring'
}

export const itemsOfKind = (
  order: OrderPreview | null | undefined,
  kind: OrderPreviewItemKind,
  prices: schemas['ProductPrice'][],
): OrderPreviewItem[] =>
  order?.items.filter((item) => classifyItem(item, prices) === kind) ?? []

export const sumItems = (
  order: OrderPreview | null | undefined,
  kind: OrderPreviewItemKind,
  prices: schemas['ProductPrice'][],
): number =>
  itemsOfKind(order, kind, prices).reduce((sum, item) => sum + item.amount, 0)

export const prorationItems = (
  order: OrderPreview | null | undefined,
): OrderPreviewItem[] => order?.items.filter((item) => item.proration) ?? []

export const meterCycleOrder = (
  preview: PreviewResponse | null | undefined,
): OrderPreview | null =>
  preview?.upcoming_orders.find(
    (order) => order.billing_reason === 'subscription_meter_cycle',
  ) ?? null

export const renewalOrder = (
  preview: PreviewResponse | null | undefined,
): OrderPreview | null =>
  preview?.upcoming_orders.find(
    (order) => order.billing_reason !== 'subscription_meter_cycle',
  ) ?? null

export const stopsCollection = (
  preview: PreviewResponse | null | undefined,
): boolean => (preview?.voided_orders.length ?? 0) > 0

export const voidedDueAmount = (
  preview: PreviewResponse | null | undefined,
): number | null =>
  preview && preview.voided_orders.length > 0
    ? preview.voided_orders.reduce((sum, order) => sum + order.due_amount, 0)
    : null

export interface ChangeSummary {
  prorations: OrderPreviewItem[]
  totalAmount: number
  dueAmount: number
}

const BILLED_NOW: ReadonlySet<schemas['SubscriptionProrationBehavior']> =
  new Set(['invoice', 'reset'])

// What a change bills: the order charged now, or the prorations it leaves on the
// renewal. Ending a trial bills now regardless of the behaviour.
export const summarizeChange = (preview: PreviewResponse): ChangeSummary => {
  const immediate = preview.immediate_order
  if (
    immediate !== null ||
    (preview.proration_behavior !== null &&
      BILLED_NOW.has(preview.proration_behavior))
  ) {
    return {
      prorations: prorationItems(immediate),
      totalAmount: immediate?.total_amount ?? 0,
      dueAmount: immediate?.due_amount ?? 0,
    }
  }
  const prorations = prorationItems(renewalOrder(preview))
  const totalAmount = prorations.reduce(
    (sum, item) => sum + item.amount + item.tax_amount,
    0,
  )
  return { prorations, totalAmount, dueAmount: totalAmount }
}
