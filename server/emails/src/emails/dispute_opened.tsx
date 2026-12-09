import {
  Button,
  Footer,
  Intro,
  Text,
  WrapperPolar,
} from '../components/foundation'
import InfoBox from '../components/InfoBox'
import type { schemas } from '../types'
import { formatDate } from '../utils/formatters'

export function DisputeOpened({
  email,
  organization_name,
  amount,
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
        .
      </Intro>
      <Text>
        Accept or counter it{' '}
        {respond_by ? (
          <>
            by{' '}
            <Text as="span" weight="bold">
              {formatDate(respond_by)}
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
          title="This dispute will be accepted automatically"
          variant="warning"
        >
          <Text noMargin>
            It is below the amount you set for small disputes, so it is accepted
            for you on {formatDate(auto_accept_at)}. To handle it yourself,
            reply on the dispute page before then.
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
  respond_by: '2026-12-20T11:53:00Z',
  auto_accept_at: null,
  url: 'https://polar.sh/dashboard/acme-inc/sales/disputes/7e259812-3ad3-442f-85de-4834cad286fb',
}

export default DisputeOpened
