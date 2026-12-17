import { useCustomerOrderPreview } from '@/hooks/queries/customerPortal'
import { prorationItems, renewalOrder, sumItems } from '@/utils/orderPreview'
import {
  getUnitLabels,
  isFreePrice,
  isSeatBasedPrice,
  isUnitBasedPrice,
} from '@/utils/product'
import {
  billsUsageOnMeterCycle,
  formatBilledMeterUnits,
} from '@/utils/subscription'
import { keyByContent } from '@/utils/keys'
import { Client, schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useMemo } from 'react'
import ProductPriceLabel from '../Products/ProductPriceLabel'
import AmountLabel from '../Shared/AmountLabel'
import {
  PortalDivider,
  PortalRow,
  PortalRows,
  PortalText,
} from './PortalPrimitives'

interface CurrentPeriodOverviewProps {
  subscription: schemas['CustomerSubscription']
  products: schemas['CustomerProduct'][]
  api: Client
}

export const CurrentPeriodOverview = ({
  subscription,
  products,
  api,
}: CurrentPeriodOverviewProps) => {
  const isTrialing = subscription.status === 'trialing'
  const isActive = subscription.status === 'active'
  const isPaused = subscription.status === 'paused'
  const isCancelingAtPeriodEnd =
    subscription.cancel_at_period_end && !subscription.ended_at

  const isResumingCharge =
    (subscription.pause_at_period_end || isPaused) &&
    subscription.resumes_at !== null &&
    !isCancelingAtPeriodEnd
  const isPausingIndefinitely =
    (subscription.pause_at_period_end || isPaused) && !subscription.resumes_at

  const shouldShowPreview =
    (isActive || isTrialing || isResumingCharge) && !isPausingIndefinitely

  const { data: orderPreview, isSuccess: isPreviewLoaded } =
    useCustomerOrderPreview(api, subscription.id, null, shouldShowPreview)
  const subscriptionPreview = renewalOrder(orderPreview)
  const productId = useMemo(() => {
    if (subscription.pending_update && subscription.pending_update.product_id) {
      return subscription.pending_update.product_id
    }
    return subscription.product_id
  }, [subscription])
  const product = products.find((product) => product.id === productId)

  // For seat-based subscriptions, surface the number of seats we'll charge for
  // next, preferring a pending update if one is scheduled.
  const seats = useMemo(() => {
    if (
      subscription.pending_update &&
      subscription.pending_update.seats != null
    ) {
      return subscription.pending_update.seats
    }
    return subscription.seats
  }, [subscription])

  const units = useMemo(() => {
    if (
      subscription.pending_update &&
      subscription.pending_update.units != null
    ) {
      return subscription.pending_update.units
    }
    return subscription.units
  }, [subscription])

  // No renewal is scheduled, e.g. pausing without a resume date.
  if (!shouldShowPreview || (isPreviewLoaded && !subscriptionPreview)) {
    return null
  }

  // Usage settled on an earlier meter cycle is shown by UpcomingUsageCharge
  const hasMeters =
    subscription.meters.length > 0 && !billsUsageOnMeterCycle(subscription)
  const prorations = prorationItems(subscriptionPreview)
  const baseAmount = sumItems(
    subscriptionPreview,
    'recurring',
    subscription.prices,
  )
  const hasProrations = prorations.length > 0
  const hasTaxes = subscriptionPreview && subscriptionPreview.tax_amount > 0
  const hasDiscount =
    subscriptionPreview && subscriptionPreview.discount_amount > 0

  const isFreeProduct = subscription.prices.some(isFreePrice)

  const isSeatBasedProduct = product?.prices.some(
    (price) =>
      price.price_currency === subscription.currency && isSeatBasedPrice(price),
  )

  const unitPrice = product?.prices.find(
    (price): price is schemas['ProductPriceUnitBased'] =>
      price.price_currency === subscription.currency && isUnitBasedPrice(price),
  )
  const isUnitBasedProduct = unitPrice != null
  const { unitLabel, unitLabelPlural } = getUnitLabels(unitPrice)

  // Use the subscription amount (except when a pending update is scheduled)
  // instead of the current product price, since we by default grandfather old subscriptions
  // on their old prices if a product price is updated
  const hasPendingProduct = subscription.pending_update?.product_id != null
  const showLockedBaseAmount =
    !hasPendingProduct && subscriptionPreview != null && baseAmount > 0

  // For subscriptions set to cancel, only show if there's still something to
  // bill: metered usage or pending prorations.
  if (isCancelingAtPeriodEnd && !hasMeters && !hasProrations) {
    return null
  }

  // Don't show for free subscriptions with nothing to bill
  const hasNextInvoice =
    !isFreeProduct || hasMeters || hasProrations || baseAmount > 0
  if (!hasNextInvoice) {
    return null
  }

  const chargeDate = isTrialing
    ? subscription.trial_end
    : isResumingCharge
      ? subscription.resumes_at
      : subscription.current_period_end

  // Determine header and label based on subscription state
  let headerTitle = 'Next charge'
  let dateLabel = 'Due'

  if (isTrialing) {
    headerTitle = 'First charge after trial'
    dateLabel = 'Trial ends'
  } else if (isCancelingAtPeriodEnd) {
    headerTitle = 'Final charge'
    dateLabel = 'Ends'
  } else if (isResumingCharge) {
    headerTitle = 'Charge on resume'
    dateLabel = 'Resumes'
  }

  const productLabel = () => {
    if (!product) {
      return ''
    }
    if (isSeatBasedProduct && seats != null) {
      return `${product.name} (${seats} ${seats === 1 ? 'seat' : 'seats'})`
    }
    if (isUnitBasedProduct && units != null) {
      return `${product.name} (${units} ${units === 1 ? unitLabel : unitLabelPlural})`
    }
    return product.name
  }

  const chargeDateLabel = `${dateLabel} ${
    chargeDate
      ? new Date(chargeDate).toLocaleDateString('en-US', {
          dateStyle: 'medium',
        })
      : 'N/A'
  }`

  const format = (amount: number) =>
    formatCurrency('compact')(amount, subscription.currency)

  const footnote = isCancelingAtPeriodEnd
    ? `This will be the final charge before the subscription ends.${
        hasMeters
          ? ' Final amount may vary based on usage until the end of the billing period.'
          : ''
      }`
    : hasMeters
      ? isActive
        ? 'Final charges may vary based on usage until the end of the billing period.'
        : isTrialing
          ? 'Final charges may vary based on usage during the trial period.'
          : 'Final charges may vary.'
      : null

  return (
    <Box
      flexDirection="column"
      rowGap="m"
      paddingTop="l"
      borderTopWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Box justifyContent="between" alignItems="baseline" columnGap="l">
        <Text variant="body" as="h4">
          {headerTitle}
        </Text>
        <PortalText tone="secondary" className="text-sm">
          {chargeDateLabel}
        </PortalText>
      </Box>

      <PortalRows>
        {product && subscriptionPreview && (
          <PortalRow
            numeric
            label={productLabel()}
            value={
              isCancelingAtPeriodEnd ? (
                'Canceled'
              ) : showLockedBaseAmount ? (
                <AmountLabel
                  amount={baseAmount}
                  currency={subscription.currency}
                  interval={subscription.recurring_interval}
                  intervalCount={subscription.recurring_interval_count}
                />
              ) : (
                <ProductPriceLabel
                  product={product}
                  currency={subscription.currency}
                />
              )
            }
          />
        )}
        {keyByContent(prorations).map(({ item: proration, key }) => (
          <PortalRow
            numeric
            key={key}
            label={proration.label}
            value={format(proration.amount)}
          />
        ))}
        {hasMeters &&
          subscription.meters.map((meter) => {
            const billedUnits = formatBilledMeterUnits(meter)
            return (
              <PortalRow
                numeric
                key={meter.id}
                label={
                  <Box as="span" display="flex" flexDirection="column">
                    <span>{meter.meter.name}</span>
                    {billedUnits && (
                      <PortalText tone="tertiary" className="text-xs">
                        {billedUnits}
                      </PortalText>
                    )}
                  </Box>
                }
                value={format(meter.amount)}
              />
            )
          })}
      </PortalRows>

      <PortalDivider />

      <PortalRows>
        {(hasTaxes || hasDiscount) && (
          <PortalRow
            numeric
            label="Subtotal"
            value={format(subscriptionPreview.subtotal_amount)}
          />
        )}
        {hasDiscount && (
          <PortalRow
            numeric
            label="Discount"
            value={format(-1 * subscriptionPreview.discount_amount)}
          />
        )}
        {hasTaxes && (
          <PortalRow
            numeric
            label="Taxes"
            value={format(subscriptionPreview.tax_amount)}
          />
        )}
        <PortalRow
          numeric
          emphasis
          label={hasMeters ? 'Estimated total' : 'Total'}
          value={
            subscriptionPreview ? (
              format(subscriptionPreview.total_amount)
            ) : (
              <PortalText tone="tertiary" className="animate-pulse">
                Loading…
              </PortalText>
            )
          }
        />
        {subscriptionPreview &&
          subscriptionPreview.applied_balance_amount !== 0 && (
            <>
              <PortalRow
                numeric
                label="Applied balance"
                value={format(subscriptionPreview.applied_balance_amount)}
              />
              <PortalRow
                numeric
                emphasis
                label="To be paid"
                value={format(subscriptionPreview.due_amount)}
              />
            </>
          )}
      </PortalRows>

      {footnote && (
        <PortalText tone="tertiary" className="text-xs">
          {footnote}
        </PortalText>
      )}
    </Box>
  )
}
