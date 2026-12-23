import {
  Button,
  EmailLink,
  Footer,
  Intro,
  Text,
  WrapperPolar,
} from '../components/foundation'
import type { schemas } from '../types'

const AFTER_YOU_RESPOND_DOCS_URL =
  'https://polar.sh/docs/features/respond-to-disputes#after-you-respond'

type Props = schemas['DisputeStatusChangedProps']

const COPY: Record<Props['update'], { headline: string; outcome: string }> = {
  under_review: {
    headline: 'Your evidence was submitted to the bank',
    outcome: 'is now with the bank',
  },
  won: {
    headline: 'Your dispute was won',
    outcome: 'was decided in your favor',
  },
  lost: {
    headline: 'Your dispute was lost',
    outcome: 'was lost',
  },
  accepted: {
    headline: 'Your dispute was accepted',
    outcome: 'was accepted',
  },
  accepted_automatically: {
    headline: 'Your dispute was accepted',
    outcome: 'was accepted automatically',
  },
}

export function DisputeStatusChanged({
  organization_name,
  amount,
  update,
  url,
}: Props) {
  const { headline, outcome } = COPY[update]
  return (
    <WrapperPolar
      preview={`A ${amount} dispute for ${organization_name} ${outcome}`}
    >
      <Intro headline={headline}>
        The dispute on a payment of{' '}
        <Text as="span" weight="bold">
          {amount}
        </Text>{' '}
        to{' '}
        <Text as="span" weight="bold">
          {organization_name}
        </Text>{' '}
        {outcome}.
      </Intro>
      {update === 'under_review' && (
        <Text>
          We'll let you know when they've decided. See what happens next{' '}
          <EmailLink href={AFTER_YOU_RESPOND_DOCS_URL}>here</EmailLink>.
        </Text>
      )}
      <Button href={url}>View the dispute</Button>
      <Text variant="caption">
        This is an automated email. Replies are not monitored.
      </Text>
      <Footer email={null} />
    </WrapperPolar>
  )
}

DisputeStatusChanged.PreviewProps = {
  email: 'merchant@example.com',
  organization_name: 'Acme Inc.',
  amount: '$20.00',
  update: 'under_review',
  url: 'https://polar.sh/dashboard/acme-inc/sales/disputes/7e259812-3ad3-442f-85de-4834cad286fb',
}

export default DisputeStatusChanged
