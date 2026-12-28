import {
  Button,
  Divider,
  EmailLink,
  FooterCustomer,
  Intro,
  Text,
  WrapperOrganization,
} from '../components/foundation'
import Benefits from '../components/Benefits'
import OrderSummary from '../components/OrderSummary'
import { order, organization, product } from '../preview'
import type { schemas } from '../types'

export function OrderConfirmation({
  email,
  organization,
  product,
  order,
  url,
}: schemas['OrderConfirmationProps']) {
  return (
    <WrapperOrganization
      organization={organization}
      preview={`Your ${order.description} purchase`}
    >
      <Intro headline="Thank you for your purchase!">
        Thank you for purchasing{' '}
        <Text as="span" weight="medium">
          {order.description}
        </Text>
        .{order.is_invoice_generated && ' Your invoice is attached.'}
        {order.receipt_number && (
          <>
            {' '}
            You can find your receipt in the{' '}
            <EmailLink href={url}>Customer Portal</EmailLink>.
          </>
        )}
      </Intro>
      {product && (
        <>
          {product.benefits.length > 0 && (
            <Benefits
              benefits={product.benefits}
              additionalCount={product.additional_benefits_count}
            />
          )}
          <Button href={url}>Access purchase</Button>
        </>
      )}
      <Divider />
      <OrderSummary order={order} />
      <FooterCustomer organization={organization} email={email} />
    </WrapperOrganization>
  )
}

OrderConfirmation.PreviewProps = {
  email: 'john@example.com',
  organization,
  product,
  order,
  url: 'https://polar.sh/acme-inc/portal/orders/12345',
}

export default OrderConfirmation
