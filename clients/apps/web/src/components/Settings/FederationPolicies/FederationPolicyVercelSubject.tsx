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
import {
  LabeledInput,
  Placeholder,
  SubjectPreview,
} from './FederationPolicySubjectFields'
import {
  buildVercelSubject,
  parseVercelSubject,
} from './federationPolicySubjects'

const CUSTOM = 'custom'

const ENVIRONMENTS: Record<string, string> = {
  production: 'Production',
  preview: 'Preview',
  development: 'Development',
  [CUSTOM]: 'Custom environment',
}

export const FederationPolicyVercelSubject = ({
  team,
  value,
  onChange,
}: {
  team: string
  value: string
  onChange: (subject: string) => void
}) => {
  const [fields, setFields] = useState(() => {
    const saved = parseVercelSubject(value)
    const environment = saved?.environment ?? 'production'
    const isPreset = environment !== CUSTOM && environment in ENVIRONMENTS
    return {
      project: saved?.project ?? '',
      choice: isPreset ? environment : CUSTOM,
      slug: isPreset ? '' : environment,
    }
  })
  const isCustom = fields.choice === CUSTOM
  const environment = isCustom ? fields.slug : fields.choice

  const update = (next: Partial<typeof fields>) => {
    const merged = { ...fields, ...next }
    setFields(merged)
    onChange(
      buildVercelSubject({
        team,
        project: merged.project.trim(),
        environment:
          merged.choice === CUSTOM ? merged.slug.trim() : merged.choice,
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
      <Box flexDirection="column" gap="xs">
        <Text variant="title">Environment</Text>
        <Box gap="s" flexDirection={{ base: 'column', sm: 'row' }}>
          <Select
            value={fields.choice}
            onValueChange={(choice) => update({ choice })}
          >
            <SelectTrigger aria-label="Environment">
              {ENVIRONMENTS[fields.choice]}
            </SelectTrigger>
            <SelectContent>
              {Object.entries(ENVIRONMENTS).map(([choice, label]) => (
                <SelectItem key={choice} value={choice}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {isCustom && (
            <Input
              aria-label="Environment slug"
              value={fields.slug}
              placeholder="staging"
              onChange={(event) => update({ slug: event.target.value })}
              autoComplete="off"
              spellCheck={false}
            />
          )}
        </Box>
      </Box>
      <SubjectPreview subject={value}>
        owner:{team}:project:
        <Placeholder value={fields.project} placeholder="project" />
        :environment:
        <Placeholder value={environment} placeholder="slug" />
      </SubjectPreview>
    </Box>
  )
}
