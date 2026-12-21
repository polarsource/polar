import {
  DisputeResponseDeadline,
  getDisputeReasonDisplay,
} from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { PropsWithChildren } from 'react'

const Emphasis = ({ children }: PropsWithChildren) => (
  <Text as="span" weight="medium">
    {children}
  </Text>
)

const Deadline = ({ dueBy }: { dueBy: Date }) => (
  <time dateTime={dueBy.toISOString()}>
    {dueBy.toLocaleString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
      timeZoneName: 'short',
    })}
  </time>
)

const DisputeSummary = ({ dispute }: { dispute: schemas['Dispute'] }) => (
  <>
    A customer disputed a{' '}
    <Emphasis>
      {formatCurrency('standard')(dispute.amount, dispute.currency)}
    </Emphasis>{' '}
    payment
    {dispute.reason && (
      <>
        {' '}
        as{' '}
        <Emphasis>
          {getDisputeReasonDisplay(dispute.reason).toLowerCase()}
        </Emphasis>
      </>
    )}
    .
  </>
)

interface ResponseInstructionsProps {
  deadline: DisputeResponseDeadline
  subject: string
}

const ResponseInstructions = ({
  deadline: { urgency, dueBy, overdue },
  subject,
}: ResponseInstructionsProps) => {
  const consequence = `${subject} is lost and the payment goes back to the customer.`
  if (overdue) {
    return `The deadline to submit evidence has passed. Respond now, or ${consequence}`
  }
  if (dueBy === null) {
    return `Submit evidence before the deadline to contest ${subject}.`
  }
  if (urgency === 'danger') {
    return (
      <>
        Submit evidence by <Deadline dueBy={dueBy} />, or {consequence}
      </>
    )
  }
  return (
    <>
      Submit evidence by <Deadline dueBy={dueBy} /> to contest {subject}.
    </>
  )
}

interface DisputesAlertDescriptionProps {
  dispute: schemas['Dispute'] | undefined
  deadline: DisputeResponseDeadline
}

export const DisputesAlertDescription = ({
  dispute,
  deadline,
}: DisputesAlertDescriptionProps) =>
  dispute ? (
    <>
      <DisputeSummary dispute={dispute} />{' '}
      <ResponseInstructions deadline={deadline} subject="the dispute" />
    </>
  ) : (
    <>
      Customers disputed payments.{' '}
      <ResponseInstructions deadline={deadline} subject="the first dispute" />
    </>
  )
