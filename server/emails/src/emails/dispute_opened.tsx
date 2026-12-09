import {
  Button,
  Footer,
  Intro,
  List,
  Text,
  WrapperPolar,
} from '../components/foundation'
import InfoBox from '../components/InfoBox'
import type { schemas } from '../types'

export function DisputeOpened({
  email,
  organization_name,
  amount,
  order_number,
  product,
  customer,
  reason,
  respond_by,
  evidence,
  auto_accept_at,
  url,
}: schemas['DisputeOpenedProps']) {
  return (
    <WrapperPolar
      preview={`A ${amount} payment to ${organization_name} was disputed`}
    >
      <Intro headline="A payment was disputed">
        A customer of{' '}
        <Text as="span" weight="bold">
          {organization_name}
        </Text>{' '}
        disputed a payment of{' '}
        <Text as="span" weight="bold">
          {amount}
        </Text>
        . {reason}
      </Intro>
      <InfoBox title="Disputed payment">
        <Text noMargin>Order {order_number}</Text>
        <Text noMargin>{product}</Text>
        {customer && <Text noMargin>{customer}</Text>}
      </InfoBox>
      {auto_accept_at && (
        <InfoBox
          title="Polar will accept this dispute for you"
          variant="warning"
        >
          <Text noMargin>
            It is below the amount you set for small disputes, so Polar accepts
            it on your behalf on {auto_accept_at}. To handle it yourself, reply
            on the dispute page before then.
          </Text>
        </InfoBox>
      )}
      <Text weight="bold">
        {respond_by ? `Respond by ${respond_by}` : 'Respond as soon as you can'}
      </Text>
      <List>
        <List.Item>
          <Text as="span" weight="bold">
            Accept
          </Text>{' '}
          if the customer is right. The dispute closes as lost, and the disputed
          amount and the processor's dispute fee are deducted from your balance.
        </List.Item>
        <List.Item>
          <Text as="span" weight="bold">
            Counter
          </Text>{' '}
          if the payment was valid, with evidence that shows it. If you win, the
          disputed amount is returned to you.
        </List.Item>
      </List>
      <Text>
        If you don't respond in time, the dispute is lost automatically and the
        funds can't be recovered.
      </Text>
      {evidence.length > 0 && (
        <>
          <Text weight="bold">Evidence that helps with this dispute</Text>
          <List>
            {evidence.map((label) => (
              <List.Item key={label}>{label}</List.Item>
            ))}
          </List>
        </>
      )}
      <Button href={url}>Respond to the dispute</Button>
      <Text variant="caption">
        This inbox isn't monitored — please don't reply to this email. To
        respond, open the dispute using the button above.
      </Text>
      <Footer email={email} />
    </WrapperPolar>
  )
}

DisputeOpened.PreviewProps = {
  email: 'merchant@example.com',
  organization_name: 'Acme Inc.',
  amount: '$20.00',
  order_number: 'ACME-0003',
  product: 'Plus Plan',
  customer: 'Ella Dalton · ella.dalton@example.com',
  reason:
    "The customer says the product or service wasn't as described or was defective.",
  respond_by: '20 December 2026 at 11:53 UTC',
  evidence: [
    'Refund policy',
    'How the customer saw the refund policy',
    'Access and usage logs',
    'Communication with the customer',
  ],
  auto_accept_at: null,
  url: 'https://polar.sh/dashboard/acme-inc/sales/disputes/7e259812-3ad3-442f-85de-4834cad286fb',
}

export default DisputeOpened
