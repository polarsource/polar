import { Text } from '@polar-sh/orbit'
import { PillLink, TitledGround } from './ground'
import { Panels, type Panel } from './Panels'
import {
  CreditsPreview,
  SeatsPreview,
  SubscriptionPreview,
  TrialPreview,
} from './previews/billing'

const MODELS: Panel[] = [
  {
    name: 'Subscriptions',
    body: 'Renewals, proration and payment recovery.',
    Preview: SubscriptionPreview,
    href: '/features/subscriptions',
  },
  {
    name: 'Trials',
    body: 'Free for a set time, then billed without a second checkout.',
    Preview: TrialPreview,
    href: '/features/trials',
  },
  {
    name: 'Credits',
    body: 'Paid up front, drawn down with every event.',
    Preview: CreditsPreview,
    href: '/features/credits',
  },
  {
    name: 'Seats',
    body: 'One billing manager, as many seats as the team needs.',
    Preview: SeatsPreview,
    href: '/features/seats',
  },
]

/** The ways to charge. */
export const Billing = () => (
  <TitledGround
    large
    id="billing"
    title="Charge the way you deliver"
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          Use one model, or combine them in a single product.
        </Text>
        <PillLink href="/features/usage-billing" label="Usage billing" />
      </>
    }
  >
    <Panels panels={MODELS} columns={2} />
  </TitledGround>
)
