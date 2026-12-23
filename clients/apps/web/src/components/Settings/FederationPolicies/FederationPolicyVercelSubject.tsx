'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import {
  LabeledInput,
  Placeholder,
  SubjectPreview,
} from './FederationPolicySubjectFields'
import {
  buildVercelSubject,
  parseVercelSubject,
} from './federationPolicySubjects'

export const FederationPolicyVercelSubject = ({
  team,
  value,
  onChange,
}: {
  team: string
  value: string
  onChange: (subject: string) => void
}) => {
  const [fields, setFields] = useState(
    () =>
      parseVercelSubject(value) ?? { project: '', environment: 'production' },
  )

  const update = (next: Partial<typeof fields>) => {
    const merged = { ...fields, ...next }
    setFields(merged)
    onChange(
      buildVercelSubject({
        team,
        project: merged.project.trim(),
        environment: merged.environment.trim(),
      }),
    )
  }

  return (
    <Box flexDirection="column" gap="l">
      <LabeledInput
        id="federation-policy-project"
        label="Project"
        value={fields.project}
        placeholder="storefront"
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
    </Box>
  )
}
