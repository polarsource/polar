'use client'

import { useAuth } from '@/hooks'
import { useListOrganizationMembers } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import {
  Avatar,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  Text,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { FederationPolicyPreset } from './federationPolicyPresets'

export const useFederationPolicySubjectLabel = (
  organizationId: string,
  preset: FederationPolicyPreset,
  subject: string,
) => {
  const { data: members, isLoading } =
    useListOrganizationMembers(organizationId)
  if (preset.value !== 'cli') return subject
  if (isLoading) return '…'
  return (
    members?.items.find((member) => member.user_id === subject)?.email ??
    subject
  )
}

const MemberLabel = ({
  member,
  isCurrentUser,
}: {
  member: schemas['OrganizationMember']
  isCurrentUser: boolean
}) => (
  <Box alignItems="center" gap="s" minWidth={0}>
    <Avatar avatar_url={member.avatar_url} name={member.email} />
    <Text as="span" truncate>
      {member.email}
      {isCurrentUser && ' (you)'}
    </Text>
  </Box>
)

export const FederationPolicyMemberSelect = ({
  organizationId,
  preset,
  value,
  onChange,
}: {
  organizationId: string
  preset: FederationPolicyPreset
  value: string
  onChange: (userId: string) => void
}) => {
  const { currentUser } = useAuth()
  const { data: members } = useListOrganizationMembers(organizationId)
  const fallbackLabel = useFederationPolicySubjectLabel(
    organizationId,
    preset,
    value,
  )
  const selected = members?.items.find((member) => member.user_id === value)

  return (
    <Box flexDirection="column" gap="s">
      <Box flexDirection="column" gap="xs">
        <Text as="label" variant="title" htmlFor="federation-policy-subject">
          {preset.subjectLabel}
        </Text>
        <Select value={value} onValueChange={onChange}>
          <SelectTrigger id="federation-policy-subject">
            {selected ? (
              <MemberLabel
                member={selected}
                isCurrentUser={selected.user_id === currentUser?.id}
              />
            ) : (
              fallbackLabel || preset.subjectPlaceholder
            )}
          </SelectTrigger>
          <SelectContent>
            {members?.items.map((member) => (
              <SelectItem
                key={member.user_id}
                value={member.user_id}
                textValue={member.email}
              >
                <MemberLabel
                  member={member}
                  isCurrentUser={member.user_id === currentUser?.id}
                />
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Box>
      <Box flexDirection="column" gap="xs">
        <Text color="muted">{preset.subjectDescription}</Text>
        {value && <Text color="muted">User ID: {value}</Text>}
      </Box>
    </Box>
  )
}
