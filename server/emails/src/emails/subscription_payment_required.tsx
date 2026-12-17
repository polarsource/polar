import {
  Button,
  FooterCustomer,
  Intro,
  Text,
  WrapperOrganization,
} from '../components/foundation'
import { organization, product } from '../preview'
import type { schemas } from '../types'

export function SubscriptionPaymentRequired({
  email,
  organization,
  product,
  url,
}: schemas['SubscriptionPaymentRequiredProps']) {
  return (
    <WrapperOrganization
      organization={organization}
      preview={`Complete your payment to start your ${product.name} subscription`}
    >
      <Intro headline="Complete your payment">
        {organization.display_name} set up a{' '}
        <Text as="span" weight="medium">
          {product.name}
        </Text>{' '}
        subscription for you. It starts as soon as you pay the first invoice.
      </Intro>
      <Button href={url}>Pay now</Button>
      <FooterCustomer organization={organization} email={email} />
    </WrapperOrganization>
  )
}

SubscriptionPaymentRequired.PreviewProps = {
  email: 'john@example.com',
  organization,
  product,
  subscription: {
    id: '12345',
    status: 'past_due',
  },
  url: 'https://polar.sh/acme-inc/portal/orders/12345/pay',
}

export default SubscriptionPaymentRequired
