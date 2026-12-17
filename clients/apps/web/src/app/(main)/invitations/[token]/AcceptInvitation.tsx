'use client'

import {
  useAcceptOrganizationInvitation,
  useOrganizationInvitation,
} from '@/hooks/queries/organizationInvitations'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { Button, Text } from '@polar-sh/orbit'
import { useRouter } from 'next/navigation'
import { InvitationShell } from './InvitationShell'

export default function AcceptInvitation({
  token,
  email,
}: {
  token: string
  email: string
}) {
  const router = useRouter()
  const {
    data: invitation,
    isLoading,
    isError,
  } = useOrganizationInvitation(token)
  const accept = useAcceptOrganizationInvitation()

  if (isLoading) {
    return null
  }

  if (isError || !invitation) {
    return (
      <InvitationShell
        title="This invitation isn't valid"
        description={`It may have expired, been revoked, or been sent to an address other than ${email}. Ask an admin of the organization to invite you again.`}
      />
    )
  }

  const onAccept = async () => {
    const { error } = await accept.mutateAsync(token)
    if (!error) {
      router.push(`/dashboard/${invitation.organization_slug}`)
    }
  }

  return (
    <InvitationShell
      title={`Join ${invitation.organization_name}`}
      description={
        invitation.inviter_email
          ? `${invitation.inviter_email} invited you to join ${invitation.organization_name} on Polar.`
          : `You're invited to join ${invitation.organization_name} on Polar.`
      }
    >
      <Button size="lg" onClick={onAccept} loading={accept.isPending}>
        Accept invitation
      </Button>
      {accept.data?.error && (
        <Text color="danger">{extractApiErrorMessage(accept.data.error)}</Text>
      )}
    </InvitationShell>
  )
}
