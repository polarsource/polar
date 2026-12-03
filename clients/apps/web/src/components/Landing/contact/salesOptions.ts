export const MONTHLY_VOLUME_OPTIONS = [
  { value: 'Not selling yet', qualifies: false },
  { value: 'Under $10k', qualifies: false },
  { value: '$10k to $50k', qualifies: true },
  { value: '$50k to $250k', qualifies: true },
  { value: '$250k to $1M', qualifies: true },
  { value: '$1M+', qualifies: true },
] as const

export const QUALIFYING_VOLUMES = MONTHLY_VOLUME_OPTIONS.filter(
  (option) => option.qualifies,
).map((option) => option.value)

export const BILLING_PLATFORM_OPTIONS = [
  'None',
  'Stripe',
  'Paddle',
  'Lemon Squeezy',
  'Chargebee',
  'In-house',
  'Other',
] as const

export const isQualifyingVolume = (value: string) =>
  QUALIFYING_VOLUMES.some((qualifying) => qualifying === value)
