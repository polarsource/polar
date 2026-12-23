'use client'

import { useAuth } from '@/hooks'
import { useListOrganizationMembers } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import {
  Avatar,
  Select,
  SelectContent,
  SelectItem,
  SelectSeparator,
  SelectTrigger,
  Text,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import {
  FederationPolicyPreset,
  POLAR_CLI_FLAG,
} from './federationPolicyPresets'
import { LabeledInput } from './FederationPolicySubjectInput'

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

const SOMEONE_ELSE = 'someone-else'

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
  const { data: members, isLoading } =
    useListOrganizationMembers(organizationId)
  const [enteringId, setEnteringId] = useState(false)
  const selected = members?.items.find((member) => member.user_id === value)
  const isSomeoneElse = enteringId || (!isLoading && !!value && !selected)

  const onSelect = (next: string) => {
    setEnteringId(next === SOMEONE_ELSE)
    onChange(next === SOMEONE_ELSE ? '' : next)
  }

  const onEnterId = (userId: string) => {
    setEnteringId(true)
    onChange(userId.trim().toLowerCase())
  }

  return (
    <Box flexDirection="column" gap="l">
      <Box flexDirection="column" gap="s">
        <Box flexDirection="column" gap="xs">
          <Text as="label" variant="title" htmlFor="federation-policy-subject">
            {preset.subjectLabel}
          </Text>
          <Select
            value={isSomeoneElse ? SOMEONE_ELSE : value}
            onValueChange={onSelect}
          >
            <SelectTrigger id="federation-policy-subject">
              {isSomeoneElse ? (
                'Someone else'
              ) : selected ? (
                <MemberLabel
                  member={selected}
                  isCurrentUser={selected.user_id === currentUser?.id}
                />
              ) : value ? (
                '…'
              ) : (
                preset.subjectPlaceholder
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
              <SelectSeparator />
              <SelectItem value={SOMEONE_ELSE}>Someone else</SelectItem>
            </SelectContent>
          </Select>
        </Box>
        <Box flexDirection="column" gap="xs">
          <Text color="muted">{preset.subjectDescription}</Text>
          {value && !isSomeoneElse && (
            <Text color="muted">User ID: {value}</Text>
          )}
        </Box>
      </Box>
      {isSomeoneElse && (
        <LabeledInput
          id="federation-policy-user-id"
          label="User ID"
          value={value}
          placeholder="00000000-0000-0000-0000-000000000000"
          description={
            <Text color="muted">
              The subject shown when they run polar auth identity{' '}
              {POLAR_CLI_FLAG}.
            </Text>
          }
          onChange={onEnterId}
        />
      )}
    </Box>
  )
}
