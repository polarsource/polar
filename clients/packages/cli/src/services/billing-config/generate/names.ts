import { record } from '@/utils/billing-config/describe'

const SECTIONS = [
  { section: 'meters', key: 'external_id' },
  { section: 'benefits', key: 'external_id' },
  { section: 'products', key: 'external_id' },
  { section: 'custom_fields', key: 'slug' },
] as const

export interface Names {
  readonly events: ReadonlyArray<string>
  readonly anyEvent: boolean
  readonly meters: ReadonlyArray<string>
  readonly benefits: ReadonlyArray<string>
  readonly products: ReadonlyArray<string>
  readonly customFields: ReadonlyArray<string>
}

export const unreadable = (input: unknown) => {
  const config = record(input)
  if (config === undefined) return 'It is not an object.'
  for (const { section, key } of SECTIONS) {
    const entries = config[section]
    if (entries === undefined) continue
    if (!Array.isArray(entries)) return `"${section}" is not a list.`
    const missing = entries.findIndex(
      (entry) => typeof record(entry)?.[key] !== 'string',
    )
    if (missing !== -1) return `${section}[${missing}] has no ${key}.`
  }
  return undefined
}

const unique = (names: ReadonlyArray<string>) => [...new Set(names)]

const idsOf = (input: unknown, section: string, key = 'external_id') => {
  const entries = record(input)?.[section]
  return unique(
    (Array.isArray(entries) ? entries : []).flatMap((entry) => {
      const id = record(entry)?.[key]
      return typeof id === 'string' ? [id] : []
    }),
  )
}

const eventNames = (filter: unknown): ReadonlyArray<string> => {
  const clause = record(filter)
  if (clause === undefined) return []
  if (Array.isArray(clause['clauses'])) {
    return clause['clauses'].flatMap(eventNames)
  }
  return clause['property'] === 'name' &&
    clause['operator'] === 'eq' &&
    typeof clause['value'] === 'string'
    ? [clause['value']]
    : []
}

const eventsByMeter = (input: unknown) => {
  const meters = record(input)?.['meters']
  return (Array.isArray(meters) ? meters : []).map((meter) =>
    eventNames(record(meter)?.['filter']),
  )
}

export interface CustomField {
  readonly slug: string
  readonly type: string
  readonly options: ReadonlyArray<string>
}

const optionValues = (properties: unknown) => {
  const options = record(properties)?.['options']
  return (Array.isArray(options) ? options : []).flatMap((option) => {
    const value = record(option)?.['value']
    return typeof value === 'string' ? [value] : []
  })
}

export const customFieldsOf = (input: unknown): ReadonlyArray<CustomField> => {
  const entries = record(input)?.['custom_fields']
  return (Array.isArray(entries) ? entries : []).flatMap((entry) => {
    const { slug, type, properties } = record(entry) ?? {}
    if (typeof slug !== 'string') return []
    return [
      {
        slug,
        type: typeof type === 'string' ? type : '',
        options: optionValues(properties),
      },
    ]
  })
}

export const namesOf = (input: unknown): Names => {
  const events = eventsByMeter(input)
  return {
    events: unique(events.flat()),
    anyEvent: events.some((names) => names.length === 0),
    meters: idsOf(input, 'meters'),
    benefits: idsOf(input, 'benefits'),
    products: idsOf(input, 'products'),
    customFields: idsOf(input, 'custom_fields', 'slug'),
  }
}
