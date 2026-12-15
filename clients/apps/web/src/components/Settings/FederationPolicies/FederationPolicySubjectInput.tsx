'use client'

import { Input, SegmentedControl, Text } from '@polar-sh/orbit'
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
      <SegmentedControl
        options={[
          { value: 'environment', label: 'Environment' },
          { value: 'branch', label: 'Branch' },
        ]}
        value={parts.kind}
        onChange={(kind) => update({ kind })}
      />
      <LabeledInput
        id="federation-policy-ref"
        label={byEnvironment ? 'Environment' : 'Branch'}
        value={parts.name}
        placeholder={byEnvironment ? 'production' : 'main'}
        onChange={(name) => update({ name })}
      />
      <Box flexDirection="column" gap="xs">
        <Text color="muted">Trusts ID tokens with exactly this subject</Text>
        <Text monospace truncate title={value}>
          {value || '—'}
        </Text>
      </Box>
    </Box>
  )
}
