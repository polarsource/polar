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
import { useState } from 'react'
import { FederationPolicyPreset } from './federationPolicyPresets'

type RefKind = 'environment' | 'branch'

interface SubjectParts {
  path: string
  kind: RefKind
  name: string
}

const buildSubject = ({ path, kind, name }: SubjectParts) => {
  if (!path.trim() || !name.trim()) return ''
  return kind === 'environment'
    ? `repo:${path}:environment:${name}`
    : `repo:${path}:ref:refs/heads/${name}`
}

const parseSubject = (subject: string): SubjectParts | null => {
  if (!subject) return { path: '', kind: 'environment', name: '' }
  const environment = /^repo:([^:]+):environment:(.+)$/.exec(subject)
  if (environment) {
    return { path: environment[1], kind: 'environment', name: environment[2] }
  }
  const branch = /^repo:([^:]+):ref:refs\/heads\/(.+)$/.exec(subject)
  return branch ? { path: branch[1], kind: 'branch', name: branch[2] } : null
}

const Placeholder = ({
  value,
  placeholder,
}: {
  value: string
  placeholder: string
}) =>
  value || (
    <Text as="span" variant="caption" monospace color="muted">
      {placeholder}
    </Text>
  )

const LabeledInput = ({
  id,
  label,
  value,
  placeholder,
  onChange,
}: {
  id: string
  label: string
  value: string
  placeholder: string
  onChange: (value: string) => void
}) => (
  <Box flexDirection="column" gap="xs">
    <Text as="label" variant="title" htmlFor={id}>
      {label}
    </Text>
    <Input
      id={id}
      value={value}
      placeholder={placeholder}
      onChange={(event) => onChange(event.target.value)}
      autoComplete="off"
      spellCheck={false}
    />
  </Box>
)

export const FederationPolicySubjectInput = ({
  preset,
  value,
  onChange,
}: {
  preset: FederationPolicyPreset
  value: string
  onChange: (subject: string) => void
}) => {
  const [parts, setParts] = useState(() =>
    preset.value === 'github' ? parseSubject(value) : null,
  )

  if (!parts) {
    return (
      <Box flexDirection="column" gap="s">
        <LabeledInput
          id="federation-policy-subject"
          label={preset.subjectLabel}
          value={value}
          placeholder={preset.subjectPlaceholder}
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

  return (
    <Box flexDirection="column" gap="l">
      <LabeledInput
        id="federation-policy-path"
        label="Repository"
        value={parts.path}
        placeholder="acme/storefront"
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
            />
          </Box>
        </Box>
      </Box>
      <Box
        paddingHorizontal="m"
        paddingVertical="s"
        borderRadius="m"
        backgroundColor="background-secondary"
        overflow="hidden"
      >
        <Text variant="caption" monospace truncate title={value || undefined}>
          repo:
          <Placeholder value={parts.path} placeholder="owner/repo" />
          {byEnvironment ? ':environment:' : ':ref:refs/heads/'}
          <Placeholder
            value={parts.name}
            placeholder={byEnvironment ? 'name' : 'branch'}
          />
        </Text>
      </Box>
    </Box>
  )
}
