'use client'

import { getDisputeDisplayStatus } from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { Status } from '@polar-sh/orbit'
import { differenceInCalendarDays } from 'date-fns'
import { useState } from 'react'

export const DisputeCountdownBadge = ({
  dispute,
  merchantResponded,
}: {
  dispute: schemas['Dispute']
  merchantResponded: boolean
}) => {
  const [now] = useState(() => new Date())

  const awaitingResponse =
    dispute.status === 'needs_response' && !merchantResponded

  if (awaitingResponse && dispute.evidence_due_by) {
    if (dispute.past_due) {
      return <Status status="Overdue" color="red" size="small" />
    }
    const days = differenceInCalendarDays(
      new Date(dispute.evidence_due_by),
      now,
    )
    const label =
      days <= 0
        ? 'Due today'
        : days === 1
          ? '1 day to respond'
          : `${days} days to respond`
    return <Status status={label} color="yellow" size="small" />
  }

  const { title, color } = getDisputeDisplayStatus(dispute, merchantResponded)
  return <Status status={title} color={color} size="small" />
}
