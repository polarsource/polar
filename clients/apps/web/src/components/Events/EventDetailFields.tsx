import { benefitsDisplayNames } from '@/components/Benefit/utils'
import { OrderEntityLink } from '@/components/Orders/OrderEntityLink'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import AmountLabel from '@/components/Shared/AmountLabel'
import { EntityLink } from '@/components/Shared/EntityLink'
import { useBenefit, useProduct } from '@/hooks/queries'
import { useMeter } from '@/hooks/queries/meters'
import { useOrder } from '@/hooks/queries/orders'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { ReactNode } from 'react'
import { BillingReasonDisplayName } from './EventCard/OrderEventCard'
import { hasDedicatedEventCard } from './utils'

export interface EventDetailField {
  label: string
  value: ReactNode
}

const asString = (value: unknown): string | undefined =>
  typeof value === 'string' && value.length > 0 ? value : undefined

// The meter a system event is about, at the customer's usage of it when the
// event has a customer.
const useMeterField = (
  event: schemas['Event'],
  base: string,
): { field: EventDetailField | null; isLoading: boolean } => {
  const meterId =
    event.source === 'system'
      ? asString((event.metadata as Record<string, unknown>).meter_id)
      : undefined
  const { data: meter, isLoading } = useMeter(meterId ?? '', {
    enabled: !!meterId,
  })
  if (!meterId || !meter) return { field: null, isLoading }
  const meterHref = `${base}/products/meters/${meter.id}`
  return {
    isLoading,
    field: {
      label: 'Meter',
      value: event.customer ? (
        <EntityLink
          kind="customerMeter"
          href={`${meterHref}/customers/${event.customer.id}`}
        >
          {meter.name}
        </EntityLink>
      ) : (
        <EntityLink kind="customerMeter" href={meterHref}>
          {meter.name}
        </EntityLink>
      ),
    },
  }
}

export const useEventDetailFields = (
  event: schemas['Event'],
  organization: schemas['Organization'],
): { fields: EventDetailField[]; isLoading: boolean } => {
  const metadata = hasDedicatedEventCard(event)
    ? (event.metadata as Record<string, unknown>)
    : {}
  const kind = hasDedicatedEventCard(event) ? event.name : null
  const base = `/dashboard/${organization.slug}`
  const { field: meterField, isLoading: isLoadingMeter } = useMeterField(
    event,
    base,
  )

  const subscriptionId = asString(metadata.subscription_id)
  const orderId = asString(metadata.order_id)
  const benefitId = asString(metadata.benefit_id)

  const { data: product, isLoading: isLoadingProduct } = useProduct(
    asString(metadata.product_id) ?? asString(metadata.new_product_id),
  )
  const { data: oldProduct, isLoading: isLoadingOldProduct } = useProduct(
    asString(metadata.old_product_id),
  )
  // Not waited on: the order link loads it too, and an order that can't be
  // read would otherwise keep the details loading as the link remounts.
  const { data: order } = useOrder(orderId)
  const { data: benefit, isLoading: isLoadingBenefit } = useBenefit(benefitId)

  const isLoading =
    isLoadingProduct ||
    isLoadingOldProduct ||
    isLoadingBenefit ||
    isLoadingMeter
  const subscriptionField: EventDetailField[] = subscriptionId
    ? [
        {
          label: 'Subscription',
          value: (
            <EntityLink
              kind="subscription"
              href={`${base}/sales/subscriptions/${subscriptionId}`}
            >
              {product?.name ?? 'Subscription'}
            </EntityLink>
          ),
        },
      ]
    : []
  const productField = (
    label: string,
    linked:
      | Pick<schemas['Product'], 'id' | 'name' | 'recurring_interval'>
      | null
      | undefined,
  ): EventDetailField[] =>
    linked
      ? [
          {
            label,
            value: (
              <ProductEntityLink organization={organization} product={linked} />
            ),
          },
        ]
      : []

  switch (kind) {
    case 'subscription.cycled':
    case 'subscription.revoked': {
      const amount = metadata.amount
      const currency = asString(metadata.currency)
      return {
        isLoading,
        fields: [
          ...subscriptionField,
          ...productField('Product', product),
          ...(typeof amount === 'number' && currency
            ? [
                {
                  label: 'Amount',
                  value: (
                    <Text>
                      <AmountLabel
                        amount={amount}
                        currency={currency}
                        interval={
                          metadata.recurring_interval as
                            | schemas['RecurringInterval']
                            | undefined
                        }
                        intervalCount={
                          metadata.recurring_interval_count as
                            | number
                            | undefined
                        }
                      />
                    </Text>
                  ),
                },
              ]
            : []),
        ],
      }
    }
    case 'subscription.product_updated':
      return {
        isLoading,
        fields: [
          ...subscriptionField,
          ...productField('From', oldProduct),
          ...productField('To', product),
        ],
      }
    case 'order.paid':
    case 'order.refunded': {
      if (!orderId) return { isLoading, fields: [] }
      // The event carries the amount too, for when the order can't be read.
      const amount =
        kind === 'order.paid' ? metadata.amount : metadata.refunded_amount
      const currency = asString(metadata.currency)
      const orderFields: EventDetailField[] = order
        ? kind === 'order.paid'
          ? [
              {
                label: 'Reason',
                value: (
                  <Text>{BillingReasonDisplayName[order.billing_reason]}</Text>
                ),
              },
              {
                label: 'Amount',
                value: (
                  <Text tabularNums>
                    {formatCurrency('compact')(
                      order.total_amount,
                      order.currency,
                    )}
                  </Text>
                ),
              },
            ]
          : [
              {
                label: 'Refunded',
                value: (
                  <Text tabularNums>
                    {formatCurrency('compact')(
                      order.refunded_amount,
                      order.currency,
                    )}
                  </Text>
                ),
              },
            ]
        : typeof amount === 'number' && currency
          ? [
              {
                label: kind === 'order.paid' ? 'Amount' : 'Refunded',
                value: (
                  <Text tabularNums>
                    {formatCurrency('compact')(amount, currency)}
                  </Text>
                ),
              },
            ]
          : []
      return {
        isLoading,
        fields: [
          {
            label: 'Order',
            value: (
              <OrderEntityLink
                organization={organization}
                orderId={orderId}
                order={order}
              />
            ),
          },
          ...subscriptionField,
          ...productField('Product', order?.product ?? product),
          ...orderFields,
        ],
      }
    }
    case 'benefit.granted':
    case 'benefit.cycled':
    case 'benefit.updated':
    case 'benefit.revoked':
    case 'benefit.manually_granted':
    case 'benefit.manually_revoked':
    case 'benefit.unrevoked':
      if (!benefit) return { isLoading, fields: [] }
      return {
        isLoading,
        fields: [
          {
            label: 'Benefit',
            value: (
              <EntityLink
                kind="benefit"
                href={`${base}/products/benefits/${benefit.id}`}
              >
                {benefit.description ?? '—'}
              </EntityLink>
            ),
          },
          {
            label: 'Type',
            value: <Text>{benefitsDisplayNames[benefit.type]}</Text>,
          },
        ],
      }
    default:
      return { isLoading, fields: meterField ? [meterField] : [] }
  }
}
