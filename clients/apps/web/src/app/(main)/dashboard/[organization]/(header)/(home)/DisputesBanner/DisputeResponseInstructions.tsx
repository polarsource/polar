import { DisputeResponseDeadline } from '@/utils/dispute'

interface Props {
  deadline: DisputeResponseDeadline
  subject: string
}

export const DisputeResponseInstructions = ({
  deadline: { urgency, dueBy, overdue },
  subject,
}: Props) => {
  const consequence = `${subject} is lost and the payment goes back to the customer.`
  if (overdue) {
    return `The deadline to submit evidence has passed. Respond now, or ${consequence}`
  }
  if (dueBy === null) {
    return `Submit evidence before the deadline to contest ${subject}.`
  }
  const dueByTime = (
    <time dateTime={dueBy.toISOString()}>
      {dueBy.toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
      })}
    </time>
  )
  return urgency === 'danger' ? (
    <>
      Submit evidence by {dueByTime}, or {consequence}
    </>
  ) : (
    <>
      Submit evidence by {dueByTime} to contest {subject}.
    </>
  )
}
