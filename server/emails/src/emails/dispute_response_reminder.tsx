import {
  Button,
  Footer,
  Intro,
  Text,
  WrapperPolar,
} from '../components/foundation'
import type { schemas } from '../types'
import { formatDate } from '../utils/formatters'

export function DisputeResponseReminder({
  email,
  organization_name,
  amount,
  respond_by,
  url,
}: schemas['DisputeResponseReminderProps']) {
  return (
    <WrapperPolar
      preview={`A ${amount} dispute for ${organization_name} still needs your response`}
    >
      <Intro headline="A dispute still needs your response">
        A customer of{' '}
        <Text as="span" weight="bold">
          {organization_name}
        </Text>{' '}
        disputed a payment of{' '}
        <Text as="span" weight="bold">
          {amount}
        </Text>{' '}
        and you haven't responded yet.
      </Intro>
      <Text>
        Accept or counter it by{' '}
        <Text as="span" weight="bold">
          {formatDate(respond_by)}
        </Text>
        . If you don't respond in time, the dispute is lost and the funds can't
        be recovered.
      </Text>
      <Button href={url}>View the dispute</Button>
      <Text variant="caption">
        Do not reply to this email. Open the dispute using the button above.
      </Text>
      <Footer email={email} />
    </WrapperPolar>
  )
}

DisputeResponseReminder.PreviewProps = {
  email: 'merchant@example.com',
  organization_name: 'Acme Inc.',
  amount: '$20.00',
  respond_by: '2026-12-20T11:53:00Z',
  url: 'https://polar.sh/dashboard/acme-inc/sales/disputes/7e259812-3ad3-442f-85de-4834cad286fb',
}

export default DisputeResponseReminder
