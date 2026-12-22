import type { Tier } from '../Pricing'

/** The order size the published break-even points assume. */
export const AVERAGE_ORDER = 40

/** What a plan costs in a month, in dollars: its fee, its share of sales and its fixed amount per order. */
export const monthlyCost = (
  tier: Tier,
  sales: number,
  averageOrder = AVERAGE_ORDER,
) =>
  tier.monthly +
  (sales * tier.percent) / 100 +
  ((sales / averageOrder) * tier.cents) / 100

/** The plan that costs least at these sales. A cheaper plan wins a tie. */
export const cheapest = (tiers: Tier[], sales: number) =>
  tiers.reduce((best, tier) =>
    monthlyCost(tier, sales) < monthlyCost(best, sales) ? tier : best,
  )

/** Monthly sales above which a plan costs less than the one it is compared with. */
export const breakEven = (
  tier: Tier,
  against: Tier,
  averageOrder = AVERAGE_ORDER,
) =>
  (tier.monthly - against.monthly) /
  ((against.percent - tier.percent) / 100 +
    (against.cents - tier.cents) / 100 / averageOrder)

export const dollars = (amount: number, digits = 0) =>
  amount.toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })

export const rate = (tier: Tier) => `${tier.percent}% + ${tier.cents}¢`
