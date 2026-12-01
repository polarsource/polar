import { useCustomerMeters } from '@/hooks/queries/customerMeters'
import { useSubscriptions } from '@/hooks/queries/subscriptions'
import { isMeteredPrice, MeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'

export interface CustomerMeterState {
  customerMeter: schemas['CustomerMeter'] | null
  // The active subscription that bills the customer for this meter.
  subscription: schemas['Subscription'] | null
  unitPrice: MeteredPrice | null
  // The period usage resets with: the meter's own cycle when the product
  // has one, otherwise the billing period.
  period: { start: Date; end: Date } | null
  isLoading: boolean
}

// The subscription that bills the meter now, with its price for it. A
// subscription keeps meters its plan used to price, so only a current
// metered price counts.
export const findMeterSubscription = (
  subscriptions: schemas['Subscription'][],
  meterId: string,
): {
  subscription: schemas['Subscription']
  unitPrice: MeteredPrice
} | null => {
  for (const subscription of subscriptions) {
    const unitPrice = subscription.prices.find(
      (price): price is MeteredPrice =>
        isMeteredPrice(price) && price.meter_id === meterId,
    )
    if (unitPrice) return { subscription, unitPrice }
  }
  return null
}

// Where a customer stands on a meter: what they used and were credited, and
// the subscription and period that usage belongs to.
export const useCustomerMeterState = (
  organization: schemas['Organization'],
  customer: Pick<schemas['Customer'], 'id'>,
  meter: Pick<schemas['Meter'], 'id'>,
): CustomerMeterState => {
  const { data: customerMeters, isPending: customerMetersPending } =
    useCustomerMeters(organization.id, {
      customer_id: customer.id,
      meter_id: meter.id,
    })
  const { data: subscriptions, isPending: subscriptionsPending } =
    useSubscriptions(organization.id, {
      customer_id: customer.id,
      active: true,
      limit: 100,
    })
  const match = findMeterSubscription(subscriptions?.items ?? [], meter.id)
  const subscription = match?.subscription ?? null
  const unitPrice = match?.unitPrice ?? null
  const period =
    subscription?.current_meter_period_start &&
    subscription.current_meter_period_end
      ? {
          start: new Date(subscription.current_meter_period_start),
          end: new Date(subscription.current_meter_period_end),
        }
      : subscription?.current_period_end
        ? {
            start: new Date(subscription.current_period_start),
            end: new Date(subscription.current_period_end),
          }
        : null

  return {
    customerMeter: customerMeters?.items[0] ?? null,
    subscription,
    unitPrice,
    period,
    isLoading: customerMetersPending || subscriptionsPending,
  }
}
