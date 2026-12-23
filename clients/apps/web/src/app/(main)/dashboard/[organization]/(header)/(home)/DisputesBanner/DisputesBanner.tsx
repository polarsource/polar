'use client'

import { useNow } from '@/components/Events/TimestampDetails'
import { useHasPermission } from '@/hooks/permissions'
import { useSupportCases } from '@/hooks/queries/supportCases'
import {
  getDisputeResponseDeadline,
  getDisputeStatusParams,
} from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { ACTION_REQUIRED_STATUS, DisputesAlert } from './DisputesAlert'

interface Props {
  organization: schemas['Organization']
}

export const DisputesBanner = ({ organization }: Props) => {
  const now = new Date(useNow(60_000))
  // Support cases are gated on `organization:manage` server-side, so only
  // admins can act on a dispute.
  const canManageOrganization = useHasPermission(
    organization.id,
    'organization:manage',
  )

  const { data } = useSupportCases(
    organization.id,
    {
      type: 'dispute',
      ...getDisputeStatusParams(ACTION_REQUIRED_STATUS),
      sorting: ['created_at'],
      limit: 100,
    },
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
