import BillingMigrationNotice from '../components/BillingMigrationNotice'
import {
  Button,
  FooterCustomer,
  Intro,
  Text,
  WrapperOrganization,
} from '../components/foundation'
import { organization, product } from '../preview'
import type { schemas } from '../types'
import { formatSubscriptionCharge } from '../utils/formatters'

export function SubscriptionRenewalReminder({
  email,
  organization,
  product,
  subscription,
  renewal_amount,
  url,
  renewal_date,
  previous_billing_provider,
}: schemas['SubscriptionRenewalReminderProps']) {
  const charge = formatSubscriptionCharge(subscription, renewal_amount)
  return (
    <WrapperOrganization
      organization={organization}
      preview={`Your ${product.name} subscription renews on ${renewal_date}`}
    >
      <Intro headline="Upcoming subscription renewal">
        Your{' '}
        <Text as="span" weight="medium">
          {product.name}
        </Text>{' '}
        subscription will automatically renew on{' '}
        <Text as="span" weight="medium">
          {renewal_date}
        </Text>
        {charge && (
          <>
            {' '}
            at{' '}
            <Text as="span" weight="medium">
              {charge}
            </Text>
          </>
        )}
        .
      </Intro>
      {previous_billing_provider && (
        <BillingMigrationNotice
          organizationName={organization.display_name}
          previousBillingProvider={previous_billing_provider}
        />
      )}
      <Text>
        If you&rsquo;d like to make any changes to your subscription, you can do
        so from your customer portal.
      </Text>
      <Button href={url}>Manage subscription</Button>
      <FooterCustomer organization={organization} email={email} />
    </WrapperOrganization>
  )
}

SubscriptionRenewalReminder.PreviewProps = {
  email: 'john@example.com',
  organization,
  product,
  subscription: {
    id: '12345',
    status: 'active',
    amount: 20000,
    currency: 'usd',
    recurring_interval: 'year',
    recurring_interval_count: 1,
    current_period_end: '2026-04-15T10:30:00Z',
    trial_end: null,
    tax_behavior: 'exclusive',
  },
  renewal_date: 'April 15, 2026',
  renewal_amount: 20000,
  previous_billing_provider: 'Stripe',
  url: 'https://polar.sh/acme-inc/portal/subscriptions/12345',
}

export default SubscriptionRenewalReminder
