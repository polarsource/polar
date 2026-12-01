import { schemas } from '@polar-sh/client'
import {
  ArrowDownToLine,
  ArrowUpToLine,
  Coins,
  Divide,
  Hash,
  Ruler,
  Shapes,
  Sigma,
  Tag,
} from '@polar-sh/orbit/icons'
import { formatProperty } from './MeterFilterReadOnlyConfiguration'

type AggregationFunction = schemas['Meter']['aggregation']['func']

export const AGGREGATION_ICONS: Record<AggregationFunction, typeof Hash> = {
  count: Hash,
  sum: Sigma,
  max: ArrowUpToLine,
  min: ArrowDownToLine,
  avg: Divide,
  unique: Shapes,
}

const AGGREGATION_NAMES: Record<AggregationFunction, string> = {
  count: 'Count',
  sum: 'Sum',
  max: 'Maximum',
  min: 'Minimum',
  avg: 'Average',
  unique: 'Unique',
}

const AGGREGATION_VERBS: Record<AggregationFunction, string> = {
  count: 'Counts',
  sum: 'Sums',
  max: 'Takes the highest',
  min: 'Takes the lowest',
  avg: 'Averages',
  unique: 'Counts unique',
}

export const getAggregationProperty = (
  aggregation: schemas['Meter']['aggregation'],
): string | null =>
  'property' in aggregation ? formatProperty(aggregation.property) : null

// "Count", or "Sum of total_tokens".
export const getAggregationLabel = (
  aggregation: schemas['Meter']['aggregation'],
): string => {
  const property = getAggregationProperty(aggregation)
  const name = AGGREGATION_NAMES[aggregation.func]
  return property ? `${name} of ${property}` : name
}

// What an aggregation does with the events a meter matches, in detail, for
// the property it reads.
const AGGREGATION_DESCRIPTIONS: Record<
  AggregationFunction,
  (property: string) => string
> = {
  count: () =>
    'Counts the events the meter matches. Each one adds 1, whatever its metadata holds. Suits things like API requests or messages sent.',
  sum: (property) =>
    `Adds up ${property} across the events the meter matches. An event with ${property} of 120 adds 120. Suits quantities like tokens or bytes.`,
  max: (property) =>
    `Takes the highest ${property} among the events in the billing period. Suits peaks, like the most storage used at once.`,
  min: (property) =>
    `Takes the lowest ${property} among the events in the billing period. Suits floors, like the fewest seats in use.`,
  avg: (property) =>
    `Averages ${property} across the events in the billing period: their sum divided by how many there are.`,
  unique: (property) =>
    `Counts the distinct values of ${property}. A value counts once per billing period, however many events carry it. Suits things like active users.`,
}

export const getAggregationDescription = (
  aggregation: schemas['Meter']['aggregation'],
): string =>
  AGGREGATION_DESCRIPTIONS[aggregation.func](
    getAggregationProperty(aggregation) ?? 'a property',
  )

const isClause = (
  clause: schemas['Filter'] | schemas['FilterClause'],
): clause is schemas['FilterClause'] => 'property' in clause

// The event names a filter matches on exactly, wherever they sit in it.
export const getEventNames = (filter: schemas['Filter']): string[] => {
  const names: string[] = []
  const visit = (clauses: schemas['Filter']['clauses']) => {
    for (const clause of clauses) {
      if (isClause(clause)) {
        if (
          clause.property === 'name' &&
          clause.operator === 'eq' &&
          typeof clause.value === 'string' &&
          clause.value !== ''
        ) {
          names.push(clause.value)
        }
      } else {
        visit(clause.clauses)
      }
    }
  }
  visit(filter.clauses)
  return [...new Set(names)]
}

export const countClauses = (filter: schemas['Filter']): number =>
  filter.clauses.reduce(
    (total, clause) =>
      total +
      (isClause(clause) ? 1 : countClauses(clause as schemas['Filter'])),
    0,
  )

export interface MeterSentence {
  verb: string
  property: string | null
  eventNames: string[]
  // Clauses beyond the event names, which the sentence leaves out.
  hasMoreConditions: boolean
}

// What a meter does, in parts for a sentence like "Sums total_tokens on
// llm.completion events".
export const describeMeter = (meter: {
  filter: schemas['Filter']
  aggregation: schemas['Meter']['aggregation']
}): MeterSentence => {
  const eventNames = getEventNames(meter.filter)
  return {
    verb: AGGREGATION_VERBS[meter.aggregation.func],
    property: getAggregationProperty(meter.aggregation),
    eventNames,
    hasMoreConditions: countClauses(meter.filter) > eventNames.length,
  }
}

export const UNIT_ICONS: Record<schemas['Meter']['unit'], typeof Hash> = {
  scalar: Ruler,
  token: Coins,
  custom: Tag,
}

// What a meter's unit changes: only how its prices and usage read, never
// what's counted or charged.
export const getUnitDescription = (
  meter: Pick<schemas['Meter'], 'unit' | 'custom_label' | 'custom_multiplier'>,
): string => {
  if (meter.unit === 'token') {
    return 'Usage reads as tokens, and prices per million tokens, like $20 / 1M tokens, instead of a tiny per-token amount. It changes how prices read, not what customers are charged.'
  }
  if (meter.unit === 'custom' && meter.custom_label) {
    const multiplier = meter.custom_multiplier ?? 1
    return multiplier > 1
      ? `Usage reads as ${meter.custom_label}, and prices per ${multiplier.toLocaleString('en-US')} of them instead of per single one. It changes how prices read, not what customers are charged.`
      : `Usage reads as ${meter.custom_label}, and prices as an amount per ${meter.custom_label}, like $0.023 / ${meter.custom_label}. It changes how prices read, not what customers are charged.`
  }
  return 'A plain number, with prices per single unit. Pick tokens or a custom unit to have prices read in those instead.'
}

export const getUnitLabel = (
  meter: Pick<schemas['Meter'], 'unit' | 'custom_label'>,
): string => {
  if (meter.unit === 'token') return 'tokens'
  if (meter.unit === 'custom' && meter.custom_label) return meter.custom_label
  return 'units'
}

const compactFormatter = new Intl.NumberFormat('en-US', {
  notation: 'compact',
  maximumFractionDigits: 1,
})
const fullFormatter = new Intl.NumberFormat('en-US', {
  maximumFractionDigits: 2,
})
const exactFormatter = new Intl.NumberFormat('en-US', {
  maximumSignificantDigits: 15,
})

export const formatQuantity = (
  value: number | string,
  {
    compact = false,
    exact = false,
  }: { compact?: boolean; exact?: boolean } = {},
): string => {
  const number = typeof value === 'string' ? parseFloat(value) : value
  if (Number.isNaN(number)) return String(value)
  if (exact) return exactFormatter.format(number)
  return compact && Math.abs(number) >= 10_000
    ? compactFormatter.format(number)
    : fullFormatter.format(number)
}

// The event explorer, narrowed to the events the meter counts over the last
// three months, and to one customer's when given.
export const getEventsExplorerHref = (
  organizationSlug: string,
  meterId: string,
  customerId?: string,
): string => {
  const params = new URLSearchParams({ range: 'last3Months', meterId })
  if (customerId) params.set('customerIds', customerId)
  return `/dashboard/${organizationSlug}/analytics/events?${params.toString()}`
}
