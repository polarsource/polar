import { schemas } from '@polar-sh/client'

export type MonthlyVolumeOption =
  | 'not_selling'
  | 'under_10k'
  | schemas['SalesMonthlyVolume']

export const MONTHLY_VOLUME_OPTIONS: {
  value: MonthlyVolumeOption
  label: string
}[] = [
  { value: 'not_selling', label: 'Not selling yet' },
  { value: 'under_10k', label: 'Under $10k' },
  { value: '10k_50k', label: '$10k to $50k' },
  { value: '50k_250k', label: '$50k to $250k' },
  { value: '250k_1m', label: '$250k to $1M' },
  { value: '1m_plus', label: '$1M+' },
]

export const isQualifyingVolume = (
  value: MonthlyVolumeOption | '',
): value is schemas['SalesMonthlyVolume'] =>
  value !== '' && value !== 'not_selling' && value !== 'under_10k'

export const BILLING_PLATFORM_OPTIONS: {
  value: schemas['SalesBillingPlatform']
  label: string
}[] = [
  { value: 'none', label: 'None' },
  { value: 'stripe', label: 'Stripe' },
  { value: 'paddle', label: 'Paddle' },
  { value: 'lemon_squeezy', label: 'Lemon Squeezy' },
  { value: 'chargebee', label: 'Chargebee' },
  { value: 'in_house', label: 'In-house' },
  { value: 'other', label: 'Other' },
]
