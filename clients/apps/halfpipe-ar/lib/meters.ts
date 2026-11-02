// The usage Northstar (Tony's business) bills its clients for. Halfpipe
// provisions these meters in the connected Polar organization.
export const METERS = {
  api_calls: {
    name: 'API calls',
    event: 'api_call',
    unit: 'call',
    aggregation: { func: 'count' },
  },
  compute_minutes: {
    name: 'Compute minutes',
    event: 'compute',
    unit: 'min',
    aggregation: { func: 'sum', property: 'minutes' },
  },
} as const

export type MeterKey = keyof typeof METERS

export const METER_KEYS = Object.keys(METERS) as MeterKey[]

// Halfpipe-namespaced so they don't collide with the org's own meters
export const meterExternalId = (key: MeterKey) => `halfpipe_${key}`
