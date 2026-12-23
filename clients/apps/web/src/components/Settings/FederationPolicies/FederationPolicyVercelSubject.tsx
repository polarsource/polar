'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import {
  LabeledInput,
  Placeholder,
  SubjectError,
  SubjectPreview,
} from './FederationPolicySubjectFields'
import {
  buildVercelSubject,
  parseVercelSubject,
} from './federationPolicySubjects'

const getPartError = (name: string, value: string) => {
  if (!value.trim()) return `Enter the ${name}`
  if (value.includes(':')) return `The ${name} can't contain a colon`
}

export const FederationPolicyVercelSubject = ({
  team,
  value,
  error,
  onChange,
}: {
  team: string
  value: string
  error?: string
  onChange: (subject: string) => void
}) => {
  const [fields, setFields] = useState(
    () =>
      parseVercelSubject(value) ?? { project: '', environment: 'production' },
  )

  const update = (next: Partial<typeof fields>) => {
    const merged = { ...fields, ...next }
    setFields(merged)
    onChange(buildVercelSubject({ ...merged, team }))
  }

  const projectError = error && getPartError('project', fields.project)
  const environmentError =
    error && getPartError('environment', fields.environment)

  return (
    <Box flexDirection="column" gap="l">
      <LabeledInput
        id="federation-policy-project"
        label="Project"
        value={fields.project}
        placeholder="storefront"
        error={projectError}
        description={
          <Text variant="caption" color="muted">
            The project&apos;s name in Vercel.
          </Text>
        }
        onChange={(project) => update({ project })}
      />
      <LabeledInput
        id="federation-policy-environment"
        label="Environment"
        value={fields.environment}
        placeholder="production"
        error={environmentError}
        description={
          <Text variant="caption" color="muted">
            production, preview, development or the slug of a custom
            environment.
          </Text>
        }
        onChange={(environment) => update({ environment })}
      />
      <SubjectPreview subject={value}>
        owner:{team}:project:
        <Placeholder value={fields.project} placeholder="project" />
        :environment:
        <Placeholder value={fields.environment} placeholder="environment" />
      </SubjectPreview>
      {!projectError && !environmentError && (
        <SubjectError>{error}</SubjectError>
      )}
    </Box>
  )
}
