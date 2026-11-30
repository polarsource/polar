import { schemas } from '@polar-sh/client'
import {
  ArrowDownToLine,
  ArrowUpToLine,
  Divide,
  Hash,
  Shapes,
  Sigma,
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

export const formatQuantity = (
  value: number | string,
  { compact = false }: { compact?: boolean } = {},
): string => {
  const number = typeof value === 'string' ? parseFloat(value) : value
  if (Number.isNaN(number)) return String(value)
  return compact && Math.abs(number) >= 10_000
    ? compactFormatter.format(number)
    : fullFormatter.format(number)
}

// The event explorer, narrowed to the events the meter matches on by name
// over the last three months. Conditions on metadata aren't carried over.
export const getEventsExplorerHref = (
  organizationSlug: string,
  filter: schemas['Filter'],
  customerId?: string,
): string => {
  const params = new URLSearchParams({ range: 'last3Months' })
  if (customerId) params.set('customerIds', customerId)
  const names = getEventNames(filter)
  if (names.length > 0) {
    // The explorer reads its lists as one comma-separated value.
    params.set('eventTypes', names.join(','))
  }
  return `/dashboard/${organizationSlug}/analytics/events?${params.toString()}`
}
