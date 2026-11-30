import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { getAggregationProperty, getEventNames } from './meterDefinition'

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

// An event the meter counts, as each SDK and cURL would send it.
export const getIngestSnippet = (
  meter: Pick<schemas['Meter'], 'filter' | 'aggregation'>,
  language: SnippetLanguage,
): string => {
  const name = getEventNames(meter.filter)[0] ?? 'my_event'
  const property = getAggregationProperty(meter.aggregation)
  const metadata: Record<string, string | number> = property
    ? { [property]: exampleValue(property) }
    : { route: '/v1/search' }
  const json = (indent: number) =>
    JSON.stringify(metadata, null, 2).replace(/\n/g, `\n${' '.repeat(indent)}`)

  if (language === 'python') {
    return `import os

from polar.v2026_10 import Polar

polar = Polar(os.environ["POLAR_ACCESS_TOKEN"]${CONFIG.IS_SANDBOX ? ', environment="sandbox"' : ''})

polar.events.ingest(
    events=[
        {
            "name": "${name}",
            "external_customer_id": "your_customer_id",
            "metadata": ${json(12)},
        }
    ]
)`
  }

  if (language === 'bash') {
    return `curl -X POST ${API_URL}/v1/events/ingest \\
  -H "Authorization: Bearer $POLAR_ACCESS_TOKEN" \\
  -H "Polar-Version: 2026-10" \\
  -H "Content-Type: application/json" \\
  -d '{
    "events": [
      {
        "name": "${name}",
        "external_customer_id": "your_customer_id",
        "metadata": ${JSON.stringify(metadata).replace(/,/g, ', ').replace(/:/g, ': ').replace(/^\{/, '{ ').replace(/\}$/, ' }')}
      }
    ]
  }'`
  }

  return `import { createPolar } from "@polar-sh/sdk/2026-10";

const polar = createPolar({
  accessToken: process.env.POLAR_ACCESS_TOKEN!,${CONFIG.IS_SANDBOX ? '\n  environment: "sandbox",' : ''}
});

await polar.events.ingest({
  events: [
    {
      name: "${name}",
      external_customer_id: "your_customer_id",
      metadata: ${json(6)},
    },
  ],
});`
}
