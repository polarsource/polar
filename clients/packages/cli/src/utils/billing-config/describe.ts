import * as ui from '@/utils/ui'

export const isSet = (value: unknown) => value !== null && value !== undefined

export const name = (input: unknown) =>
  ui.printable(String(input)).replace(/\s+/g, ' ').trim()

const OPERATORS: Record<string, string> = {
  eq: '=',
  ne: '!=',
  gt: '>',
  gte: '>=',
  lt: '<',
  lte: '<=',
  like: '~',
  not_like: '!~',
}

export const record = (input: unknown): Record<string, unknown> | undefined =>
  typeof input === 'object' && input !== null && !Array.isArray(input)
    ? (input as Record<string, unknown>)
    : undefined

// Custom fields are keyed by slug, everything else by external_id
export const entryKey = (entry: unknown) => {
  const key = record(entry)?.['external_id'] ?? record(entry)?.['slug']
  return typeof key === 'string' ? key : undefined
}

const clause = (input: Record<string, unknown>) =>
  `${name(input['property'])} ${OPERATORS[String(input['operator'])] ?? name(input['operator'])} ${JSON.stringify(input['value'])}`

export const ALL_EVENTS = 'all events'

export const filter = (
  input: Record<string, unknown>,
  nested = false,
): string => {
  const clauses = (input['clauses'] as unknown[]).map((item) => {
    const value = record(item)
    if (!value) return JSON.stringify(item)
    return 'conjunction' in value ? filter(value, true) : clause(value)
  })
  if (clauses.length === 0) return ALL_EVENTS
  if (clauses.length === 1) return clauses[0] ?? ''
  const conjunction = String(input['conjunction']).toUpperCase()
  return nested
    ? `(${clauses.join(` ${conjunction} `)})`
    : clauses.join(`\n${conjunction} `)
}

export const aggregation = (input: Record<string, unknown>) =>
  input['property'] === undefined
    ? name(input['func'])
    : `${name(input['func'])}(${name(input['property'])})`

const minorUnits = (code: string) =>
  new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: code,
  }).resolvedOptions().maximumFractionDigits ?? 2

const MAX_FRACTION_DIGITS = 20

const scaleOf = (minor: unknown) => {
  const plain = /^-?\d+(?:\.(\d+))?$/.exec(String(minor))
  const fraction =
    plain === null
      ? (Number(minor).toFixed(MAX_FRACTION_DIGITS).split('.')[1] ?? '')
      : (plain[1] ?? '')
  return fraction.replace(/0+$/, '').length
}

export const money = (minor: unknown, currency: unknown) => {
  const code = String(currency).toUpperCase()
  const units = Number(minor)
  if (!Number.isFinite(units) || !/^[A-Z]{3}$/.test(code)) {
    return `${name(minor)} ${name(currency)}`
  }
  const digits = minorUnits(code)
  const amount = units / 10 ** digits
  const minimum = Number.isInteger(amount) ? 0 : digits
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: code,
    minimumFractionDigits: minimum,
    maximumFractionDigits: Math.max(
      minimum,
      Math.min(MAX_FRACTION_DIGITS, scaleOf(minor) + digits),
    ),
  })
    .format(amount)
    .replace(/ /g, ' ')
}

export const count = (input: unknown) =>
  typeof input === 'number' ? input.toLocaleString('en-US') : name(input)

export class Rendered {
  readonly text: string
  constructor(text: string) {
    this.text = text
  }
}

interface PriceGroup {
  readonly label: string
  readonly text: Rendered
}

const SCALES = [1, 1_000, 1_000_000]

const wholeMinor = (minor: unknown, scale: number) =>
  Number.isInteger(Number((Number(minor) * scale).toPrecision(15)))

export const unitScale = (minors: ReadonlyArray<unknown>) =>
  minors.some((minor) => Math.abs(Number(minor)) < 1)
    ? (SCALES.find((scale) =>
        minors.every((minor) => wholeMinor(minor, scale)),
      ) ?? 1)
    : 1

export const scaled = (minor: unknown, scale: number) =>
  scale === 1 ? minor : Number((Number(minor) * scale).toPrecision(15))

const capOf = (item: Record<string, unknown>) =>
  item['cap_amount'] === undefined || item['cap_amount'] === null
    ? []
    : [`capped at ${money(item['cap_amount'], item['price_currency'])}`]

const TAX_LABELS: Record<string, string> = {
  inclusive: 'tax inclusive',
  exclusive: 'tax exclusive',
  location: 'tax by location',
}

export const taxOf = (item: Record<string, unknown>) => {
  const behavior = item['tax_behavior']
  return typeof behavior === 'string'
    ? [TAX_LABELS[behavior] ?? `tax ${name(behavior)}`]
    : []
}

const singular = (label: unknown) => {
  const english = record(record(label)?.['en'])
  const one = english?.['=1'] ?? english?.['one'] ?? english?.['other']
  return typeof one === 'string' ? name(one) : undefined
}

const range = (bound: unknown, previous: number, usage: boolean) => {
  if (usage) {
    if (typeof bound === 'number') return `up to ${count(bound)}`
    return previous === 0 ? 'any amount' : `over ${count(previous)}`
  }
  return typeof bound === 'number'
    ? `${count(previous + 1)}–${count(bound)}`
    : `${count(previous + 1)}+`
}

const tiersOf = (item: Record<string, unknown>) => {
  const tiers = record(item['tiers'])
  return (Array.isArray(tiers?.['tiers']) ? tiers['tiers'] : []).map(record)
}

const unitAmounts = (item: Record<string, unknown>): unknown[] =>
  item['amount_type'] === 'metered_unit'
    ? [item['unit_amount']]
    : tiersOf(item).map((tier) => tier?.['unit_amount'])

export const tiered = (
  item: Record<string, unknown>,
  peers: ReadonlyArray<unknown> = [],
) => {
  const tiers = record(item['tiers'])
  const list = tiersOf(item)
  const known = list.filter((tier) => tier !== undefined)
  if (known.length === 0 || known.length !== list.length) return undefined
  const usage = item['amount_type'] === 'metered_tiers'
  const scale = unitScale([...unitAmounts(item), ...peers])
  const steps = known.map((tier, index) => {
    const previous = known[index - 1]?.['bound']
    const amount = money(
      scaled(tier['unit_amount'], scale),
      item['price_currency'],
    )
    return [
      range(tier['bound'], typeof previous === 'number' ? previous : 0, usage),
      `${amount}${scale === 1 ? '' : ` per ${count(scale)}`}`,
    ] as const
  })
  const minimum = Number(item['minimum_units'])
  const width = Math.max(...steps.map(([label]) => label.length))
  return [
    [
      name(tiers?.['type']),
      ...(minimum > 1 ? [`minimum ${count(minimum)}`] : []),
    ].join(', '),
    ...steps.map(([label, amount]) => `${label.padEnd(width)}  ${amount}`),
    ...capOf(item),
  ]
}

const UNITS: Record<string, (item: Record<string, unknown>) => string> = {
  seat_based: () => 'seat',
  unit_based: (item) => singular(item['unit_label']) ?? 'unit',
  metered_tiers: (item) => name(item['meter']),
}

export const tierUnit = (item: Record<string, unknown>) =>
  UNITS[String(item['amount_type'])]?.(item)

const priceLabel = (item: Record<string, unknown>) => {
  const currency = String(item['price_currency']).toUpperCase()
  if (item['amount_type'] === 'fixed') return currency
  const unit = UNITS[String(item['amount_type'])]
  return `${currency} per ${unit === undefined ? name(item['meter']) : unit(item)}`
}

// A price is shown in the unit its counterpart on the other side of a diff uses
const peerAmounts = (
  item: Record<string, unknown>,
  others: ReadonlyArray<unknown>,
) =>
  others.flatMap((other) => {
    const peer = record(other)
    return peer !== undefined && priceLabel(peer) === priceLabel(item)
      ? unitAmounts(peer).filter(isSet)
      : []
  })

const price = (
  item: Record<string, unknown>,
  others: ReadonlyArray<unknown>,
): PriceGroup | undefined => {
  const peers = peerAmounts(item, others)
  if (item['amount_type'] === 'fixed') {
    return {
      label: priceLabel(item),
      text: new Rendered(
        [
          money(item['price_amount'], item['price_currency']),
          ...taxOf(item),
        ].join('\n'),
      ),
    }
  }
  const unit = UNITS[String(item['amount_type'])]
  if (unit !== undefined) {
    const lines = tiered(item, peers)
    return lines === undefined
      ? undefined
      : {
          label: priceLabel(item),
          text: new Rendered([...lines, ...taxOf(item)].join('\n')),
        }
  }
  if (item['amount_type'] !== 'metered_unit') return undefined
  const scale = unitScale([item['unit_amount'], ...peers])
  const amount = money(
    scaled(item['unit_amount'], scale),
    item['price_currency'],
  )
  return {
    label: priceLabel(item),
    text: new Rendered(
      [
        `${amount}${scale === 1 ? '' : ` per ${count(scale)}`}`,
        ...capOf(item),
        ...taxOf(item),
      ].join('\n'),
    ),
  }
}

export const priceGroups = (
  input: unknown,
  other: unknown = undefined,
): PriceGroup[] | undefined => {
  if (!Array.isArray(input) || input.length === 0) return undefined
  const others = Array.isArray(other) ? other : []
  const groups = new Map<string, string[]>()
  for (const item of input) {
    const value = record(item)
    const group = value === undefined ? undefined : price(value, others)
    if (group === undefined) return undefined
    groups.set(group.label, [
      ...(groups.get(group.label) ?? []),
      group.text.text,
    ])
  }
  return [...groups].map(([label, texts]) => ({
    label,
    text: new Rendered(texts.join('\n')),
  }))
}

const prices = (items: unknown[]) =>
  priceGroups(items)
    ?.map(({ label, text }) => `${label}: ${text.text.replaceAll('\n', ', ')}`)
    .join('\n')

const credit = (input: Record<string, unknown>) =>
  `${count(input['units'])} ${name(input['meter'])} credits${input['rollover'] === true ? ', unused credits roll over' : ''}${input['prorate'] === true ? ', prorated on plan changes' : ''}`

const scalars = (items: unknown[]) =>
  items.every((item) => typeof item === 'string' || typeof item === 'number')
    ? items.map((item) => name(item)).join(', ')
    : undefined

export const describeValue = (input: unknown): string | undefined => {
  if (input instanceof Rendered) return input.text
  if (Array.isArray(input)) {
    return input.length === 0 ? 'none' : (prices(input) ?? scalars(input))
  }
  const value = record(input)
  if (!value) return undefined
  if ('conjunction' in value && Array.isArray(value['clauses'])) {
    return filter(value)
  }
  if ('func' in value) return aggregation(value)
  if ('amount_type' in value) {
    return prices([value])
  }
  if ('units' in value && 'meter' in value) return credit(value)
  return undefined
}
