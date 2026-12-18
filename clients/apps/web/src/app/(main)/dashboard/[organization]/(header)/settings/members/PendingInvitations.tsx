'use client'

import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { useToast } from '@/components/Toast/use-toast'
import {
  usePendingOrganizationInvitations,
  useRevokeOrganizationInvitation,
} from '@/hooks/queries/organizationInvitations'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import {
  Button,
  DataTable,
  DataTableColumnDef,
  DataTableColumnHeader,
  Text,
  Truncated,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { useState } from 'react'
import { ROLE_LABELS } from './constants'

type Invitation = schemas['OrganizationInvitation']

export const PendingInvitations = ({
  organizationId,
  canManageMembers,
}: {
  organizationId: string
  canManageMembers: boolean
}) => {
  const { toast } = useToast()
  const { data: invitations } =
    usePendingOrganizationInvitations(organizationId)
  const revoke = useRevokeOrganizationInvitation(organizationId)
  const [invitationToRevoke, setInvitationToRevoke] =
    useState<Invitation | null>(null)
  const { show, hide, isShown } = useModal()

  if (!invitations?.items.length) {
    return null
  }

  const onConfirmRevoke = async () => {
    if (!invitationToRevoke) return
    const { error } = await revoke.mutateAsync(invitationToRevoke.id)
    toast(
      error
        ? {
            title: 'Failed to revoke invitation',
            description: extractApiErrorMessage(error),
          }
        : {
            title: 'Invitation revoked',
            description: `${invitationToRevoke.email} can no longer join with this invitation.`,
          },
    )
  }

  const columns: DataTableColumnDef<Invitation>[] = [
    {
      accessorKey: 'email',
      size: 300,
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="Email" />
      ),
      cell: ({ row: { original: invitation } }) => (
        <Truncated>
          <Text as="span">{invitation.email}</Text>
        </Truncated>
      ),
    },
    {
      accessorKey: 'role',
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="Role" />
      ),
      cell: ({ row: { original: invitation } }) => (
        <Text>{ROLE_LABELS[invitation.role]}</Text>
      ),
    },
    {
      accessorKey: 'expires_at',
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="Expires on" />
      ),
      cell: ({ row: { original: invitation } }) => (
        <FormattedDateTime datetime={invitation.expires_at} />
      ),
    },
    {
      id: 'actions',
      header: () => null,
      cell: ({ row: { original: invitation } }) =>
        canManageMembers ? (
          <Box justifyContent="end">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setInvitationToRevoke(invitation)
                show()
              }}
            >
              Revoke
            </Button>
          </Box>
        ) : null,
    },
  ]

  return (
    <Box flexDirection="column" rowGap="m">
      <Text variant="heading-xxs" as="h2">
        Pending invitations
      </Text>
      <DataTable columns={columns} data={invitations.items} isLoading={false} />
      <ConfirmModal
        isShown={isShown}
        hide={hide}
        onConfirm={onConfirmRevoke}
        title="Revoke Invitation"
        description={`Are you sure you want to revoke the invitation sent to ${invitationToRevoke?.email}?`}
        destructive
        destructiveText="Revoke"
      />
    </Box>
  )
}
