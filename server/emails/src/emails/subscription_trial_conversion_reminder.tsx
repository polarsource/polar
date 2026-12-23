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

export function SubscriptionTrialConversionReminder({
  email,
  organization,
  product,
  subscription,
  renewal_amount,
  url,
  conversion_date,
  previous_billing_provider,
}: schemas['SubscriptionTrialConversionReminderProps']) {
  const charge = formatSubscriptionCharge(subscription, renewal_amount)
  return (
    <WrapperOrganization
      organization={organization}
      preview={`Your ${product.name} trial is ending on ${conversion_date}`}
    >
      <Intro headline="Your trial is ending soon">
        Your{' '}
        <Text as="span" weight="medium">
          {product.name}
        </Text>{' '}
        trial will end on{' '}
        <Text as="span" weight="medium">
          {conversion_date}
        </Text>{' '}
        and your subscription will convert to a paid plan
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
        If you&rsquo;d like to make any changes or cancel before your trial
        ends, you can do so from your customer portal.
      </Text>
      <Button href={url}>Manage subscription</Button>
      <FooterCustomer organization={organization} email={email} />
    </WrapperOrganization>
  )
}

SubscriptionTrialConversionReminder.PreviewProps = {
  email: 'john@example.com',
  organization,
  product,
  subscription: {
    id: '12345',
    status: 'trialing',
    amount: 2000,
    currency: 'usd',
    recurring_interval: 'month',
    recurring_interval_count: 1,
    current_period_end: '2026-04-15T10:30:00Z',
    trial_end: '2026-03-17T10:30:00Z',
    tax_behavior: 'exclusive',
  },
  conversion_date: 'March 17, 2026',
  renewal_amount: 2000,
  previous_billing_provider: 'Stripe',
  url: 'https://polar.sh/acme-inc/portal/subscriptions/12345',
}

export default SubscriptionTrialConversionReminder
