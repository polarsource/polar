'use client'

import { useAcceptOrganizationInvitation } from '@/hooks/queries/organizationInvitations'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { useRouter } from 'next/navigation'
import { InvitationShell, invitationSummary } from './InvitationShell'

export default function AcceptInvitation({
  token,
  invitation,
}: {
  token: string
  invitation: schemas['OrganizationInvitationPreview']
}) {
  const router = useRouter()
  const accept = useAcceptOrganizationInvitation()

  const onAccept = async () => {
    const { error } = await accept.mutateAsync(token)
    if (!error) {
      router.push(`/dashboard/${invitation.organization_slug}`)
    }
  }

  return (
    <InvitationShell
      title={`Join ${invitation.organization_name}`}
      description={invitationSummary(invitation)}
    >
      <Button size="lg" fullWidth onClick={onAccept} loading={accept.isPending}>
        Accept invitation
      </Button>
      {accept.data?.error && (
        <Text color="danger">{extractApiErrorMessage(accept.data.error)}</Text>
      )}
    </InvitationShell>
  )
}
