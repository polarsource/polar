'use client'

import { DisputeResponseDeadline } from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { Alert } from '@polar-sh/orbit'
import { useRouter } from 'next/navigation'
import { DisputesAlertDescription } from './DisputesAlertDescription'

export const ACTION_REQUIRED_STATUS: schemas['DisputeStatus'] = 'needs_response'

const getTimeLeft = (daysLeft: number) => {
  if (daysLeft <= 0) {
    return 'today'
  }
  return daysLeft === 1 ? 'by tomorrow' : `within ${daysLeft} days`
}

const getSingleTitle = ({
  urgency,
  daysLeft,
  overdue,
}: DisputeResponseDeadline) => {
  if (overdue) {
    return 'Your dispute response is overdue'
  }
  if (urgency === 'info' || daysLeft === null) {
    return 'You have a dispute that needs a response'
  }
  return `Respond to your dispute ${getTimeLeft(daysLeft)}`
}

const getMultipleTitle = (
  count: number,
  { urgency, daysLeft, overdue }: DisputeResponseDeadline,
) => {
  if (overdue) {
    return `${count} disputes need a response and one is overdue`
  }
  if (urgency === 'info' || daysLeft === null) {
    return `You have ${count} disputes that need a response`
  }
  return `${count} disputes need a response, the first ${getTimeLeft(daysLeft)}`
}

interface DisputesAlertProps {
  organization: schemas['Organization']
  count: number
  dispute: schemas['Dispute'] | undefined
  deadline: DisputeResponseDeadline
}

export const DisputesAlert = ({
  organization,
  count,
  dispute,
  deadline,
}: DisputesAlertProps) => {
  const router = useRouter()
  const disputesPath = `/dashboard/${organization.slug}/sales/disputes`
  const { title, actionText, actionPath } = dispute
    ? {
        title: getSingleTitle(deadline),
        actionText: 'Submit evidence',
        actionPath: `${disputesPath}/${dispute.id}/respond`,
      }
    : {
        title: getMultipleTitle(count, deadline),
        actionText: 'Review disputes',
        actionPath: `${disputesPath}?status=${ACTION_REQUIRED_STATUS}`,
      }

  return (
    <Alert
      variant={deadline.urgency}
      surface={deadline.urgency === 'danger' ? 'danger' : 'secondary'}
      title={title}
      description={
        <DisputesAlertDescription dispute={dispute} deadline={deadline} />
      }
      actions={[{ text: actionText, onClick: () => router.push(actionPath) }]}
    />
  )
}
