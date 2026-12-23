import { estimateMeteredCost } from '@/components/Products/ProductForm/Pricing/utils'
import { isMeteredPrice, MeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'

export interface MeterCreditOption {
  meter: schemas['Meter']
  balance: number
  credited: number
  unitPrice: MeteredPrice | null
  productName: string | null
}

/** Live meters, plus older versions the customer is billed on or has a row on. */
export const getMeterCreditVersions = (
  liveMeters: schemas['Meter'][],
  subscriptions: schemas['Subscription'][],
  customerMeters: schemas['CustomerMeter'][],
): MeterCreditOption[] => {
  const meteredPrices = subscriptions.flatMap((subscription) =>
    subscription.prices
      .filter(isMeteredPrice)
      .map((price) => ({ price, subscription })),
  )

  // subscription.meters keeps meters from earlier products
  const billedMeters = subscriptions
    .flatMap((subscription) => subscription.meters.map((m) => m.meter))
    .filter((meter) =>
      meteredPrices.some(({ price }) => price.meter_id === meter.id),
    )
  const customerVersions = customerMeters.map((cm) => cm.meter)

  const meters = new Map<string, schemas['Meter']>()
  for (const meter of [...liveMeters, ...billedMeters, ...customerVersions]) {
    if (!meter.archived_at) meters.set(meter.id, meter)
  }

  return [...meters.values()]
    .sort(
      (a, b) =>
        a.name.localeCompare(b.name) ||
        b.created_at.localeCompare(a.created_at),
    )
    .map((meter) => {
      const billing = meteredPrices.find(
        ({ price }) => price.meter_id === meter.id,
      )
      const customerMeter = customerMeters.find(
        (cm) => cm.meter_id === meter.id,
      )
      return {
        meter,
        balance: customerMeter?.balance ?? 0,
        credited: customerMeter?.credited_units ?? 0,
        unitPrice: billing?.price ?? null,
        productName: billing?.subscription.product.name ?? null,
      }
    })
}

export const meterKey = (meter: schemas['Meter']) =>
  meter.external_id ?? meter.id

/** One version per meter: the one the customer is on. */
export const getMeterCreditOptions = (
  versions: MeterCreditOption[],
  customerVersionId?: string,
): MeterCreditOption[] => {
  const keys = [...new Set(versions.map(({ meter }) => meterKey(meter)))]
  return keys.map((key) => {
    const group = versions.filter(({ meter }) => meterKey(meter) === key)
    return (
      group.find(({ meter }) => meter.id === customerVersionId) ??
      group.find(({ unitPrice }) => unitPrice) ??
      group.find(({ meter, credited }) => !meter.is_current && credited > 0) ??
      group.find(({ meter }) => meter.is_current) ??
      group[0]
    )
  })
}

/** The version the API's error says the customer is on. */
export const getCustomerVersion = (
  errors: schemas['ValidationError'][],
  versions: MeterCreditOption[],
  submittedMeterId: string,
): MeterCreditOption | undefined => {
  const message = errors.find((error) => error.loc.at(-1) === 'meter_id')?.msg
  return versions.find(
    ({ meter }) => meter.id !== submittedMeterId && message?.includes(meter.id),
  )
}

export interface CreditPreview {
  balanceAfter: number
  overage: { before: number; after: number; currency: string } | null
}

export const getCreditPreview = (
  { balance, unitPrice }: MeterCreditOption,
  units: number,
): CreditPreview => {
  const balanceAfter = balance + units
  if (!unitPrice || balance >= 0) {
    return { balanceAfter, overage: null }
  }
  const overageCost = (value: number) =>
    value < 0 ? estimateMeteredCost(unitPrice, -value) : 0
  return {
    balanceAfter,
    overage: {
      before: overageCost(balance),
      after: overageCost(balanceAfter),
      currency: unitPrice.price_currency,
    },
  }
}

export const MAX_CREDIT_UNITS = 1_000_000_000

const stripSeparators = (input: string) => input.replace(/[\s,_]/g, '')

export const validateCreditUnits = (input: string): true | string => {
  const digits = stripSeparators(input)
  if (!digits) return 'Enter an amount'
  if (!/^\d+$/.test(digits)) return 'Enter a whole number'
  const units = Number(digits)
  if (units < 1) return 'Enter at least 1 credit'
  if (units > MAX_CREDIT_UNITS) return 'Enter at most 1,000,000,000 credits'
  return true
}

export const parseCreditUnits = (input: string): number | null =>
  validateCreditUnits(input) === true ? Number(stripSeparators(input)) : null

export const formatCredits = (units: number) =>
  `${units.toLocaleString('en-US')} ${units === 1 ? 'credit' : 'credits'}`
