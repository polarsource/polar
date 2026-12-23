import { getDisputeReasonDisplay } from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'

interface Props {
  dispute: schemas['Dispute']
}

export const DisputeSummary = ({ dispute }: Props) => (
  <>
    A customer disputed a{' '}
    <Text as="span" weight="medium">
      {formatCurrency('standard')(dispute.amount, dispute.currency)}
    </Text>{' '}
    payment
    {dispute.reason && (
      <>
        {' '}
        as{' '}
        <Text as="span" weight="medium">
          {getDisputeReasonDisplay(dispute.reason).toLowerCase()}
        </Text>
      </>
    )}
    .
  </>
)
