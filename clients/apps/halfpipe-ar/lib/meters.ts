export const SIMULATION_SECONDS = 10

// What each organization bills its clients for. Halfpipe keeps the definitions
// and provisions a matching meter in the connected Polar organization.
export const AGGREGATIONS = ['count', 'sum', 'max', 'min', 'avg'] as const

export type Aggregation =
  | { func: 'count' }
  | { func: Exclude<(typeof AGGREGATIONS)[number], 'count'>; property: string }

export type Meter = {
  key: string
  name: string
  event: string
  unit: string
  aggregation: Aggregation
  // Default price for new schedules, in cents per unit, may be fractional
  rate: number
}

export type UsageEvent = {
  meter: Meter
  timestamp: Date
  // The aggregated property's value, for meters that don't just count
  value?: number
}

export const DEFAULT_METERS: Meter[] = [
  {
    key: 'api_calls',
    name: 'API calls',
    event: 'api_call',
    unit: 'call',
    aggregation: { func: 'count' },
    rate: 0.25,
  },
  {
    key: 'compute_minutes',
    name: 'Compute minutes',
    event: 'compute',
    unit: 'min',
    aggregation: { func: 'sum', property: 'minutes' },
    rate: 12,
  },
]

// Halfpipe-namespaced so they don't collide with the org's own meters
export const meterExternalId = (key: string) => `halfpipe_${key}`

export const describeMeter = ({ aggregation, event }: Meter) =>
  aggregation.func === 'count'
    ? `Counts ${event} events`
    : `${aggregation.func[0].toUpperCase()}${aggregation.func.slice(1)} of ${aggregation.property} on ${event} events`
