import type {
  AppliedEntry,
  LoadedConfig,
  ServerError,
} from '@/schemas/BillingConfig'
import { count, money, name, record } from '@/utils/billing-config/describe'
import { indexOf } from '@/utils/billing-config/versions'

export const PRICE_JUMP = 'price_jump'

// ponytail: one fixed ratio; make it a setting if real price changes trip it
const JUMP = 10

type Price = Record<string, unknown>
type Path = ReadonlyArray<string | number>

interface Amount {
  readonly path: Path
  readonly minor: unknown
}

const tiersOf = (price: Price) => {
  const tiers = record(price['tiers'])?.['tiers']
  return Array.isArray(tiers) ? tiers : []
}

const amountsOf = (price: Price): ReadonlyArray<Amount> => {
  if (price['amount_type'] === 'fixed') {
    return [{ path: ['price_amount'], minor: price['price_amount'] }]
  }
  if (price['amount_type'] === 'metered_unit') {
    return [{ path: ['unit_amount'], minor: price['unit_amount'] }]
  }
  return tiersOf(price).map((tier, index) => ({
    path: ['tiers', 'tiers', index, 'unit_amount'],
    minor: record(tier)?.['unit_amount'],
  }))
}

const pricesOf = (value: unknown): ReadonlyArray<Price> =>
  (Array.isArray(value) ? value : [])
    .map(record)
    .filter((price) => price !== undefined)

const sameKind = (a: Price, b: Price) =>
  a['amount_type'] === b['amount_type'] && a['meter'] === b['meter']

const currencyOf = (price: Price) =>
  String(price['price_currency']).toLowerCase()

const isJump = (ratio: number) =>
  Number.isFinite(ratio) && ratio > 0 && (ratio >= JUMP || ratio <= 1 / JUMP)

const times = (ratio: number) =>
  ratio >= 1
    ? `${count(Math.round(ratio))} times higher`
    : `${count(Math.round(1 / ratio))} times lower`

const ADVICE = {
  script:
    "Amounts in a TypeScript config are in the currency's main unit: usd(15) is $15.00.",
  data: 'Amounts in a JSON config are in cents: 1500 is $15.00.',
}

const label = (price: Price) => {
  const currency = currencyOf(price).toUpperCase()
  return price['meter'] === undefined
    ? currency
    : `${currency} per ${name(price['meter'])}`
}

const fileIndex = (
  config: LoadedConfig,
  { section }: AppliedEntry,
  index: number,
  price: Price,
) => {
  const entries = record(config.input)?.[section]
  const prices = Array.isArray(entries)
    ? record(entries[index])?.['prices']
    : undefined
  return (Array.isArray(prices) ? prices : []).findIndex((item) => {
    const written = record(item)
    return (
      written !== undefined &&
      sameKind(written, price) &&
      (written['price_currency'] === undefined ||
        currencyOf(written) === currencyOf(price))
    )
  })
}

const jumpsOf = (config: LoadedConfig, entry: AppliedEntry, index: number) =>
  entry.diff
    .filter(({ field }) => field === 'prices')
    .flatMap(({ before, after }) =>
      pricesOf(after).flatMap((price) => {
        const was = pricesOf(before).find(
          (old) =>
            sameKind(old, price) && currencyOf(old) === currencyOf(price),
        )
        const old = was === undefined ? [] : amountsOf(was)
        const next = amountsOf(price)
        if (old.length !== next.length) return []
        const written = fileIndex(config, entry, index, price)
        return next.flatMap((amount, tier) => {
          const ratio = Number(amount.minor) / Number(old[tier]?.minor)
          if (!isJump(ratio)) return []
          return [
            {
              severity: 'warning',
              type: PRICE_JUMP,
              loc:
                written === -1
                  ? [entry.section, index, 'prices']
                  : [entry.section, index, 'prices', written, ...amount.path],
              msg: `The ${label(price)} price goes from ${money(old[tier]?.minor, price['price_currency'])} to ${money(amount.minor, price['price_currency'])}, ${times(ratio)}. ${config.generated ? ADVICE.script : ADVICE.data}`,
              input: amount.minor,
            } satisfies typeof ServerError.Type,
          ]
        })
      }),
    )

export const priceJumps = (
  config: LoadedConfig,
  planned: ReadonlyArray<AppliedEntry>,
): ReadonlyArray<typeof ServerError.Type> =>
  planned
    .filter(
      ({ section, action }) => section === 'products' && action === 'updated',
    )
    .flatMap((entry) => {
      const index = indexOf(config, entry)
      return index === -1 ? [] : jumpsOf(config, entry, index)
    })
