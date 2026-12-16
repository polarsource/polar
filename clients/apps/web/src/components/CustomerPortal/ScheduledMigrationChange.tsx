import { renderMeteredPrice } from '@/components/Products/ProductPriceLabel'
import AmountLabel from '@/components/Shared/AmountLabel'
import { isMeteredPrice, type MeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { resolveBenefitIcon } from '../Benefit/utils'
import { PortalRow, PortalRows, PortalText } from './PortalPrimitives'

type Price = schemas['ProductPrice']

export interface PriceChange {
  key: string
  label: string
  from: Price | null
  to: Price | null
}

const fixedPrice = (prices: Price[]) =>
  prices.find((price) => price.amount_type === 'fixed') ?? null

const fixedAmount = (price: Price | null) =>
  price && 'price_amount' in price ? price.price_amount : null

const meteredByMeterName = (prices: Price[]) =>
  new Map(
    prices
      .filter((price): price is MeteredPrice => isMeteredPrice(price))
      .map((price) => [price.meter.name, price] as const),
  )

const meteredAmount = (price: MeteredPrice) =>
  price.amount_type === 'metered_unit'
    ? price.unit_amount
    : JSON.stringify(price.tiers.tiers)

export const isMigrationChange = (
  subscription: schemas['CustomerSubscription'],
) => !!subscription.pending_update?.catalog_migration_id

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

  const prices: PriceChange[] = []
  const currentFixed = fixedPrice(subscription.prices)
  const nextFixed = fixedPrice(nextProduct.prices)
  if (fixedAmount(currentFixed) !== fixedAmount(nextFixed)) {
    prices.push({
      key: 'base',
      label: 'Price',
      from: currentFixed,
      to: nextFixed,
    })
  }

  // Meters are versioned with the catalog, so the same meter has a new ID on the new version.
  const currentMetered = meteredByMeterName(subscription.prices)
  const nextMetered = meteredByMeterName(nextProduct.prices)
  for (const name of new Set([
    ...currentMetered.keys(),
    ...nextMetered.keys(),
  ])) {
    const from = currentMetered.get(name) ?? null
    const to = nextMetered.get(name) ?? null
    if (from && to && meteredAmount(from) === meteredAmount(to)) continue
    prices.push({ key: `meter-${name}`, label: name, from, to })
  }

  // Benefits are versioned too: an unchanged benefit may come back with a new ID.
  const current = subscription.product.benefits
  const next = nextProduct.benefits
  const isSameBenefit = (
    a: (typeof current)[number],
    b: (typeof current)[number],
  ) => a.id === b.id || a.description === b.description

  return {
    nextName:
      nextProduct.name !== subscription.product.name ? nextProduct.name : null,
    prices,
    added: next.filter((b) => !current.some((c) => isSameBenefit(b, c))),
    removed: current.filter((b) => !next.some((n) => isSameBenefit(b, n))),
  }
}

// Only the first row carries the label; the extra top space sets each list apart.
const BenefitRows = ({
  label,
  benefits,
  tone,
}: {
  label: string
  benefits: schemas['CustomerProduct']['benefits']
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

export const MigrationChangeSetBy = ({
  subscription,
}: {
  subscription: schemas['CustomerSubscription']
}) => (
  <PortalText tone="tertiary" className="text-sm whitespace-nowrap">
    Set by {subscription.product.organization.name}
  </PortalText>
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
    if (isMeteredPrice(price)) return renderMeteredPrice(price)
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
          key={price.key}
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
