import { Ground } from './home/ground'
import { PlanPicker } from './home/PlanPicker'

export type Tier = {
  name: string
  desc: string
  /** Dollars a month. */
  monthly: number
  /** What each transaction costs: a share of it, and a fixed amount in cents. */
  percent: number
  cents: number
  features: string[]
}

export const TIERS: Tier[] = [
  {
    name: 'Starter',
    desc: 'For validating ideas.',
    monthly: 0,
    percent: 5,
    cents: 50,
    features: ['All features to sell', 'Standard support'],
  },
  {
    name: 'Pro',
    desc: 'For builders & early teams.',
    monthly: 20,
    percent: 3.8,
    cents: 40,
    features: ['Preview access to new features', 'Prioritized support'],
  },
  {
    name: 'Growth',
    desc: 'For scaling startups.',
    monthly: 100,
    percent: 3.6,
    cents: 35,
    features: ['Preview access to new features', 'Prioritized support'],
  },
  {
    name: 'Scale',
    desc: 'For fast growing businesses.',
    monthly: 400,
    percent: 3.4,
    cents: 30,
    features: [
      'Preview access to new features',
      'Shared Slack channel',
      'P1 Support',
      'Single Sign-On',
    ],
  },
]

/** The plans, and which of them costs least for what you sell. */
export const Pricing = () => (
  <Ground id="pricing" ruled={false}>
    <PlanPicker tiers={TIERS} />
  </Ground>
)
