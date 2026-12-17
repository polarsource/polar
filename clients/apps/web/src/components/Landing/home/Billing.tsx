import { Text } from '@polar-sh/orbit'
import { PillLink, TitledGround } from './ground'
import { Panels, type Panel } from './Panels'
import {
  CreditsPreview,
  SeatsPreview,
  SubscriptionPreview,
} from './previews/billing'

const MODELS: Panel[] = [
  {
    name: 'Subscriptions',
    body: 'Renewals, proration and payment recovery.',
    light: 'subscriptions',
    Preview: SubscriptionPreview,
    href: '/features/subscriptions',
  },
  {
    name: 'Credits',
    body: 'Paid up front, drawn down with every event.',
    light: 'credits',
    Preview: CreditsPreview,
    href: '/features/credits',
  },
  {
    name: 'Seats',
    body: 'One billing manager, as many seats as the team needs.',
    light: 'seats',
    Preview: SeatsPreview,
    href: '/features/seats',
  },
]

/** The ways to charge. */
export const Billing = () => (
  <TitledGround
    id="billing"
    ruled={false}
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
    <Panels panels={MODELS} columns={3} />
  </TitledGround>
)
