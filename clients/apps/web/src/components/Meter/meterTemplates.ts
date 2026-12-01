import { schemas } from '@polar-sh/client'

export interface MeterTemplate {
  key: string
  name: string
  meter: Pick<
    schemas['MeterCreate'],
    'name' | 'filter' | 'aggregation' | 'unit' | 'custom_label'
  >
}

const eventNamed = (name: string): schemas['Filter'] => ({
  conjunction: 'and',
  clauses: [
    {
      conjunction: 'or',
      clauses: [{ property: 'name', operator: 'eq', value: name }],
    },
  ],
})

// Common meters, ready to fill in. None aggregates unique values, which
// organizations billing from reducers can't create.
export const METER_TEMPLATES: MeterTemplate[] = [
  {
    key: 'api-requests',
    name: 'API requests',
    meter: {
      name: 'API requests',
      filter: eventNamed('api.request'),
      aggregation: { func: 'count' },
      unit: 'scalar',
    },
  },
  {
    key: 'llm-tokens',
    name: 'LLM tokens',
    meter: {
      name: 'LLM tokens',
      filter: eventNamed('llm.completion'),
      aggregation: { func: 'sum', property: 'total_tokens' },
      unit: 'token',
    },
  },
  {
    key: 'compute-time',
    name: 'Compute time',
    meter: {
      name: 'Compute time',
      filter: eventNamed('job.completed'),
      aggregation: { func: 'sum', property: 'duration_seconds' },
      unit: 'custom',
      custom_label: 'seconds',
    },
  },
  {
    key: 'storage',
    name: 'Storage',
    meter: {
      name: 'Storage',
      filter: eventNamed('storage.snapshot'),
      aggregation: { func: 'max', property: 'gb' },
      unit: 'custom',
      custom_label: 'GB',
    },
  },
]

export const BLANK_METER: MeterTemplate['meter'] = {
  name: '',
  filter: eventNamed(''),
  aggregation: { func: 'count' },
  unit: 'scalar',
}

export const getMeterTemplate = (key: string | null) =>
  METER_TEMPLATES.find((template) => template.key === key)?.meter ?? BLANK_METER
