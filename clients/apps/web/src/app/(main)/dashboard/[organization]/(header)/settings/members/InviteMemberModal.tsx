import { useToast } from '@/components/Toast/use-toast'
import { useInviteOrganizationMember } from '@/hooks/queries/org'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Button } from '@polar-sh/orbit'
import {
  Input,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@polar-sh/orbit'
import { schemas } from '@polar-sh/client'
import { useState } from 'react'

type AssignableRole = schemas['OrganizationMemberInvite']['role']

export function InviteMemberModal({
  organizationId,
  onClose,
}: {
  organizationId: string
  onClose: () => void
}) {
  const { toast } = useToast()
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<AssignableRole>('member')
  const inviteMember = useInviteOrganizationMember(organizationId)

  const handleInvite = async () => {
    if (!email) return

    try {
      const result = await inviteMember.mutateAsync({ email, role })
      if (result.response.status === 409) {
        toast({
          title: 'Already a member',
          description: `${email} is already a member of this organization.`,
        })
      } else if (result.response.status === 429) {
        toast({
          title: 'Too many invitations',
          description:
            'Your organization has sent too many invitations. Please try again later.',
        })
      } else if (result.data) {
        toast({
          title: 'Invitation sent',
          description: `${email} can join once they accept the invitation.`,
        })
        onClose()
      } else if (result.error) {
        toast({
          title: 'Invite failed',
          description: 'Failed to invite user. Please try again.',
        })
      }
    } catch {
      toast({
        title: 'Invite failed',
        description: 'Failed to invite user. Please try again.',
      })
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    handleInvite()
  }

  return (
    <Box
      as="form"
      onSubmit={handleSubmit}
      flexDirection="column"
      rowGap="xl"
      padding="2xl"
    >
      <Text variant="heading-xxs" as="h3">
        Invite User
      </Text>
      <Input
        type="email"
        placeholder="Enter email address"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        autoFocus
      />
      <Select
        value={role}
        onValueChange={(value) => setRole(value as AssignableRole)}
      >
        <SelectTrigger>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="admin">Admin</SelectItem>
          <SelectItem value="finance">Finance</SelectItem>
          <SelectItem value="member">Member</SelectItem>
        </SelectContent>
      </Select>
      <Box columnGap="s">
        <Button
          type="submit"
          disabled={!email || inviteMember.isPending}
          loading={inviteMember.isPending}
        >
          Send Invite
        </Button>
        <Button type="button" variant="ghost" onClick={onClose}>
          Cancel
        </Button>
      </Box>
    </Box>
  )
}
