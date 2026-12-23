'use client'

import {
  Input,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  Text,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { toast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { Copy } from '@polar-sh/orbit/icons'
import { useState } from 'react'
import { FederationPolicyPreset } from './federationPolicyPresets'
import {
  LabeledInput,
  Placeholder,
  SubjectError,
  SubjectPreview,
} from './FederationPolicySubjectFields'
import {
  buildSubject,
  getVercelTeam,
  parseSubject,
  parseVercelSubject,
  RefKind,
  SubjectParts,
} from './federationPolicySubjects'
import { FederationPolicyVercelSubject } from './FederationPolicyVercelSubject'

const REPOSITORY_ID_COMMAND = `gh api repos/OWNER/REPO --jq '"\\(.owner.login)@\\(.owner.id)/\\(.name)@\\(.id)"'`

const CopyRepositoryIdCommand = () => {
  const safeCopy = useSafeCopy(toast)
  return (
    <button
      type="button"
      className="cursor-pointer"
      title={REPOSITORY_ID_COMMAND}
      onClick={async () => {
        await safeCopy(REPOSITORY_ID_COMMAND)
        toast({ title: 'Command copied' })
      }}
    >
      <Box
        as="span"
        display="inline-flex"
        alignItems="center"
        gap="xs"
        color={{ base: 'text-secondary', hover: 'text-primary' }}
      >
        <Copy size={12} aria-hidden="true" />
        <Text as="span" variant="caption" color="inherit">
          Copy gh command
        </Text>
      </Box>
    </button>
  )
}

export const FederationPolicySubjectInput = ({
  preset,
  issuer,
  value,
  error,
  onChange,
}: {
  preset: FederationPolicyPreset
  issuer: string
  value: string
  error?: string
  onChange: (subject: string) => void
}) => {
  const [parts, setParts] = useState(() =>
    preset.value === 'github' ? parseSubject(value) : null,
  )

  const vercelTeam = getVercelTeam(issuer)
  // Decided once, so the inputs don't switch while someone types.
  const [showVercelFields] = useState(
    () =>
      preset.value === 'vercel' &&
      (!value || parseVercelSubject(value)?.team === vercelTeam),
  )

  if (showVercelFields) {
    return (
      <FederationPolicyVercelSubject
        team={vercelTeam}
        value={value}
        error={error}
        onChange={onChange}
      />
    )
  }

  if (!parts) {
    return (
      <Box flexDirection="column" gap="s">
        <LabeledInput
          id="federation-policy-subject"
          label={preset.subjectLabel}
          value={value}
          placeholder={preset.subjectPlaceholder}
          error={error}
          onChange={onChange}
        />
        {preset.subjectDescription && (
          <Text color="muted">{preset.subjectDescription}</Text>
        )}
      </Box>
    )
  }

  const update = (next: Partial<SubjectParts>) => {
    const merged = { ...parts, ...next }
    setParts(merged)
    onChange(buildSubject(merged))
  }
  const byEnvironment = parts.kind === 'environment'

  const path = parts.path.trim()
  const pathError = !path
    ? 'Enter the repository'
    : !path.includes(':') && preset.subjectPattern?.value.test(`repo:${path}`)
      ? undefined
      : preset.subjectPattern?.message
  const repositoryError = error ? pathError : undefined
  const nameError =
    error && !parts.name.trim() ? `Enter the ${parts.kind}` : undefined

  return (
    <Box flexDirection="column" gap="l">
      <LabeledInput
        id="federation-policy-path"
        label="Repository"
        value={parts.path}
        placeholder="acme@1234/storefront@5678"
        error={repositoryError}
        description={
          <Box alignItems="center" gap="m" flexWrap="wrap">
            <Text variant="caption" color="muted">
              New repositories use OWNER@ID/REPO@ID.
            </Text>
            <CopyRepositoryIdCommand />
          </Box>
        }
        onChange={(path) => update({ path })}
      />
      <Box flexDirection="column" gap="xs">
        <Text variant="title">Runs from</Text>
        <Box gap="s">
          <Select
            value={parts.kind}
            onValueChange={(kind) => update({ kind: kind as RefKind })}
          >
            <SelectTrigger className="w-36" aria-label="Runs from">
              {byEnvironment ? 'Environment' : 'Branch'}
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="environment">Environment</SelectItem>
              <SelectItem value="branch">Branch</SelectItem>
            </SelectContent>
          </Select>
          <Box flex={1} minWidth={0}>
            <Input
              aria-label={byEnvironment ? 'Environment' : 'Branch'}
              value={parts.name}
              placeholder={byEnvironment ? 'production' : 'main'}
              onChange={(event) => update({ name: event.target.value })}
              autoComplete="off"
              spellCheck={false}
              aria-invalid={!!nameError}
              aria-describedby={
                nameError ? 'federation-policy-ref-error' : undefined
              }
            />
          </Box>
        </Box>
        <SubjectError id="federation-policy-ref-error">
          {nameError}
        </SubjectError>
      </Box>
      <SubjectPreview subject={value}>
        repo:
        <Placeholder value={parts.path} placeholder="owner/repo" />
        {byEnvironment ? ':environment:' : ':ref:refs/heads/'}
        <Placeholder
          value={parts.name}
          placeholder={byEnvironment ? 'name' : 'branch'}
        />
      </SubjectPreview>
      {!repositoryError && !nameError && <SubjectError>{error}</SubjectError>}
    </Box>
  )
}
