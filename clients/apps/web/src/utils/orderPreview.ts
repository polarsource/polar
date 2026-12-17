import { schemas } from '@polar-sh/client'

type OrderPreview = schemas['OrderPreview']
type OrderPreviewItemType = schemas['OrderPreviewItemType']

type PreviewResponse = Pick<
  schemas['OrderPreviewResponse'] | schemas['CustomerOrderPreviewResponse'],
  'immediate_order' | 'upcoming_orders' | 'proration_behavior'
> & { voided_orders: Pick<schemas['Order'], 'due_amount'>[] }

export const itemsOfType = (
  order: OrderPreview | null | undefined,
  type: OrderPreviewItemType,
): schemas['OrderPreviewItem'][] =>
  order?.items.filter((item) => item.type === type) ?? []

export const sumItems = (
  order: OrderPreview | null | undefined,
  type: OrderPreviewItemType,
): number =>
  itemsOfType(order, type).reduce((sum, item) => sum + item.amount, 0)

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
  prorations: schemas['OrderPreviewItem'][]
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
      prorations: itemsOfType(immediate, 'proration'),
      totalAmount: immediate?.total_amount ?? 0,
      dueAmount: immediate?.due_amount ?? 0,
    }
  }
  const prorations = itemsOfType(renewalOrder(preview), 'proration')
  const totalAmount = prorations.reduce(
    (sum, item) => sum + item.amount + item.tax_amount,
    0,
  )
  return { prorations, totalAmount, dueAmount: totalAmount }
}
