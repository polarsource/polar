import { renderMeteredPrice } from '@/components/Products/ProductPriceLabel'
import AmountLabel from '@/components/Shared/AmountLabel'
import { isMeteredPrice, type MeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { resolveBenefitIcon } from '../Benefit/utils'
import { PortalRow, PortalRows, PortalText } from './PortalPrimitives'

type Price = schemas['ProductPrice']

type Benefit = schemas['CustomerProduct']['benefits'][number]

type PriceChange = {
  label: string
  from: Price | null
  to: Price | null
}

const fixedPrice = (prices: Price[]) =>
  prices.find((price) => price.amount_type === 'fixed') ?? null

const fixedAmount = (price: Price | null) =>
  price && 'price_amount' in price ? price.price_amount : null

const rate = (price: MeteredPrice) =>
  JSON.stringify([
    'tiers' in price ? price.tiers : price.unit_amount,
    price.cap_amount,
  ])

export const getScheduledMigrationChange = (
  subscription: schemas['CustomerSubscription'],
  products: schemas['CustomerProduct'][],
) => {
  const nextProduct = products.find(
    (product) => product.id === subscription.pending_update?.product_id,
  )
  if (!nextProduct) {
    return { nextName: null, prices: [], added: [], removed: [] }
  }

  const nextPrices = nextProduct.prices.filter(
    (price) => price.price_currency === subscription.currency,
  )
  const prices: PriceChange[] = []
  const currentFixed = fixedPrice(subscription.prices)
  const nextFixed = fixedPrice(nextPrices)
  if (fixedAmount(currentFixed) !== fixedAmount(nextFixed)) {
    prices.push({ label: 'Price', from: currentFixed, to: nextFixed })
  }

  const currentUsage = subscription.prices.filter(isMeteredPrice)
  const nextUsage = nextPrices.filter(isMeteredPrice)
  const meterNames = new Set(
    [...currentUsage, ...nextUsage].map((price) => price.meter.name),
  )
  for (const name of meterNames) {
    const from = currentUsage.find((price) => price.meter.name === name) ?? null
    const to = nextUsage.find((price) => price.meter.name === name) ?? null
    if (from && to && rate(from) === rate(to)) continue
    prices.push({ label: name, from, to })
  }

  const current = subscription.product.benefits
  const next = nextProduct.benefits
  const isSameBenefit = (a: Benefit, b: Benefit) =>
    a.id === b.id || (a.type === b.type && a.description === b.description)

  return {
    nextName:
      nextProduct.name !== subscription.product.name ? nextProduct.name : null,
    prices,
    added: next.filter((b) => !current.some((c) => isSameBenefit(b, c))),
    removed: current.filter((b) => !next.some((n) => isSameBenefit(b, n))),
  }
}

const BenefitRows = ({
  label,
  benefits,
  tone,
}: {
  label: string
  benefits: Benefit[]
  tone: 'primary' | 'secondary'
}) =>
  benefits.length === 0 ? null : (
    <Box flexDirection="column" rowGap="s" paddingTop="m">
      {benefits.map((benefit, index) => (
        <PortalRow
          key={benefit.id}
          label={index === 0 ? label : ''}
          value={
            <Box
              as="span"
              display="inline-flex"
              alignItems="center"
              columnGap="s"
            >
              <PortalText tone={tone}>
                {resolveBenefitIcon(benefit.type, 'h-3 w-3')}
              </PortalText>
              <PortalText tone={tone}>{benefit.description}</PortalText>
            </Box>
          }
        />
      ))}
    </Box>
  )

export const MigrationChangeDetails = ({
  subscription,
  products,
}: {
  subscription: schemas['CustomerSubscription']
  products: schemas['CustomerProduct'][]
}) => {
  const pendingUpdate = subscription.pending_update
  if (!pendingUpdate) {
    return null
  }
  const change = getScheduledMigrationChange(subscription, products)

  const renderPrice = (price: Price | null) => {
    if (!price) return 'None'
    if (isMeteredPrice(price))
      return (
        <>
          {renderMeteredPrice(price)}
          {price.cap_amount != null &&
            `, capped at ${formatCurrency('standard')(price.cap_amount, price.price_currency)}`}
        </>
      )
    const amount = fixedAmount(price)
    return amount && subscription.currency ? (
      <AmountLabel
        amount={amount}
        currency={subscription.currency}
        interval={subscription.recurring_interval}
        intervalCount={subscription.recurring_interval_count}
      />
    ) : (
      'Free'
    )
  }

  return (
    <PortalRows>
      {change.nextName && (
        <PortalRow
          label="Product"
          value={`${subscription.product.name} → ${change.nextName}`}
        />
      )}
      {change.prices.map((price) => (
        <PortalRow
          key={price.label}
          numeric
          label={price.label}
          value={
            <>
              {renderPrice(price.from)} → {renderPrice(price.to)}
            </>
          }
        />
      ))}
      {pendingUpdate.seats !== null && (
        <PortalRow
          label="Seats"
          value={`${subscription.seats} → ${pendingUpdate.seats}`}
        />
      )}
      {pendingUpdate.units !== null && (
        <PortalRow
          label="Units"
          value={`${subscription.units} → ${pendingUpdate.units}`}
        />
      )}
      <PortalRow
        label="Takes effect"
        value={
          <FormattedDateTime
            datetime={pendingUpdate.applies_at}
            dateStyle="medium"
            resolution="day"
          />
        }
      />
      <BenefitRows
        label="You'll get access to"
        benefits={change.added}
        tone="primary"
      />
      <BenefitRows
        label="You'll lose access to"
        benefits={change.removed}
        tone="secondary"
      />
    </PortalRows>
  )
}
