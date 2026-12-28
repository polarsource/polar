import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { getEventNames } from './meterDefinition'

export type SnippetLanguage = 'typescript' | 'python' | 'bash'

export const SNIPPET_LANGUAGES: { value: SnippetLanguage; label: string }[] = [
  { value: 'typescript', label: 'TypeScript' },
  { value: 'python', label: 'Python' },
  { value: 'bash', label: 'cURL' },
]

const API_URL = CONFIG.IS_SANDBOX
  ? 'https://sandbox-api.polar.sh'
  : 'https://api.polar.sh'

// An example value for the property the meter aggregates.
const exampleValue = (property: string): number =>
  /token/i.test(property)
    ? 1250
    : /second|duration|ms\b/i.test(property)
      ? 42
      : 1

type Metadata = { [key: string]: string | number | Metadata }

// Sets a dotted metadata path, nesting as it goes.
const setPath = (target: Metadata, path: string, value: string | number) => {
  const parts = path.replace(/^metadata\./, '').split('.')
  let node = target
  for (const part of parts.slice(0, -1)) {
    if (typeof node[part] !== 'object') node[part] = {}
    node = node[part] as Metadata
  }
  node[parts[parts.length - 1]] = value
}

// A value the clause accepts, or null when any value is fine.
const satisfying = (
  clause: schemas['FilterClause'],
): string | number | null => {
  const { operator, value } = clause
  if (typeof value === 'boolean') return null
  if (operator === 'eq' || operator === 'like') return value
  if (typeof value !== 'number') return null
  if (operator === 'gt') return value + 1
  if (operator === 'lt') return value - 1
  if (operator === 'gte' || operator === 'lte') return value
  return null
}

// Metadata for an event the filter lets through: every clause of an "and",
// the first of an "or".
const filterMetadata = (filter: schemas['Filter'], metadata: Metadata) => {
  const clauses =
    filter.conjunction === 'or' ? filter.clauses.slice(0, 1) : filter.clauses
  for (const clause of clauses) {
    if (!('property' in clause)) {
      filterMetadata(clause, metadata)
    } else if (clause.property !== 'name' && clause.property !== 'timestamp') {
      const value = satisfying(clause)
      if (value !== null) setPath(metadata, clause.property, value)
    }
  }
}

// An event the meter counts, as each SDK and cURL would send it.
export const getIngestSnippet = (
  meter: Pick<schemas['Meter'], 'filter' | 'aggregation'>,
  language: SnippetLanguage,
): string => {
  const name = getEventNames(meter.filter)[0] ?? 'my_event'
  const metadata: Metadata = {}
  filterMetadata(meter.filter, metadata)
  // The timestamp is the event's own, not metadata.
  const property =
    'property' in meter.aggregation &&
    !['timestamp', 'name', 'source'].includes(meter.aggregation.property)
      ? meter.aggregation.property
      : null
  if (property) setPath(metadata, property, exampleValue(property))
  if (Object.keys(metadata).length === 0) metadata.route = '/v1/search'
  const json = (indent: number) =>
    JSON.stringify(metadata, null, 2).replace(/\n/g, `\n${' '.repeat(indent)}`)
  // A JSON string is a valid string literal in TypeScript and Python alike.
  const nameLiteral = JSON.stringify(name)

  if (language === 'python') {
    return `import os

from polar.v2026_10 import Polar

polar = Polar(os.environ["POLAR_ACCESS_TOKEN"]${CONFIG.IS_SANDBOX ? ', environment="sandbox"' : ''})

polar.events.ingest(
    events=[
        {
            "name": ${nameLiteral},
            "external_customer_id": "your_customer_id",
            "metadata": ${json(12)},
        }
    ]
)`
  }

  if (language === 'bash') {
    const body = `{
    "events": [
      {
        "name": ${nameLiteral},
        "external_customer_id": "your_customer_id",
        "metadata": ${json(8)}
      }
    ]
  }`
    // Single-quoted for the shell, so a quote inside closes, escapes and
    // reopens it.
    return `curl -X POST ${API_URL}/v1/events/ingest \\
  -H "Authorization: Bearer $POLAR_ACCESS_TOKEN" \\
  -H "Polar-Version: 2026-10" \\
  -H "Content-Type: application/json" \\
  -d '${body.replace(/'/g, `'\\''`)}'`
  }

  return `import { createPolar } from "@polar-sh/sdk/2026-10";

const polar = createPolar({
  accessToken: process.env.POLAR_ACCESS_TOKEN!,${CONFIG.IS_SANDBOX ? '\n  environment: "sandbox",' : ''}
});

await polar.events.ingest({
  events: [
    {
      name: ${nameLiteral},
      external_customer_id: "your_customer_id",
      metadata: ${json(6)},
    },
  ],
});`
}
