'use client'

import { useHasPermission } from '@/hooks/permissions'
import { useSupportCases } from '@/hooks/queries/supportCases'
import { getDisputeResponseDeadline } from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { useState } from 'react'
import { ACTION_REQUIRED_STATUS, DisputesAlert } from './DisputesAlert'

interface DisputesBannerProps {
  organization: schemas['Organization']
}

export const DisputesBanner = ({ organization }: DisputesBannerProps) => {
  const [now] = useState(() => new Date())
  // Support cases are gated on `organization:manage` server-side, so only
  // admins can act on a dispute.
  const canManageOrganization = useHasPermission(
    organization.id,
    'organization:manage',
  )

  const { data } = useSupportCases(
    organization.id,
    { type: 'dispute', dispute_status: ACTION_REQUIRED_STATUS, limit: 100 },
    canManageOrganization,
  )

  const count = data?.pagination.total_count ?? 0

  if (!canManageOrganization || !data || count === 0) {
    return null
  }

  const disputes = data.items.flatMap((item) =>
    item.type === 'dispute' ? [item.dispute] : [],
  )

  return (
    <DisputesAlert
      organization={organization}
      count={count}
      dispute={count === 1 ? disputes[0] : undefined}
      deadline={getDisputeResponseDeadline(disputes, now)}
    />
  )
}
