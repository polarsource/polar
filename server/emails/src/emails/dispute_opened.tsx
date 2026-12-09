import {
  Button,
  Footer,
  Intro,
  Text,
  WrapperPolar,
} from '../components/foundation'
import InfoBox from '../components/InfoBox'
import type { schemas } from '../types'

export function DisputeOpened({
  email,
  organization_name,
  amount,
  reason,
  respond_by,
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
      <Text>
        Accept or counter it{' '}
        {respond_by ? (
          <>
            by{' '}
            <Text as="span" weight="bold">
              {respond_by}
            </Text>
          </>
        ) : (
          'as soon as you can'
        )}
        . If you don't respond in time, the dispute is lost and the funds can't
        be recovered.
      </Text>
      {auto_accept_at && (
        <InfoBox
          title="Polar will accept this dispute for you"
          variant="warning"
        >
          <Text noMargin>
            It is below the amount you set for small disputes, so Polar accepts
            it on {auto_accept_at}. To handle it yourself, reply on the dispute
            page before then.
          </Text>
        </InfoBox>
      )}
      <Button href={url}>View the dispute</Button>
      <Text variant="caption">
        Do not reply to this email. Open the dispute using the button above.
      </Text>
      <Footer email={email} />
    </WrapperPolar>
  )
}

DisputeOpened.PreviewProps = {
  email: 'merchant@example.com',
  organization_name: 'Acme Inc.',
  amount: '$20.00',
  reason:
    "The customer says the product or service wasn't as described or was defective.",
  respond_by: '20 December 2026 at 11:53 UTC',
  auto_accept_at: null,
  url: 'https://polar.sh/dashboard/acme-inc/sales/disputes/7e259812-3ad3-442f-85de-4834cad286fb',
}

export default DisputeOpened
