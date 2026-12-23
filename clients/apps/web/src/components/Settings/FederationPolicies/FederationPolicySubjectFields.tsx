'use client'

import { Input, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReactNode } from 'react'

export const Placeholder = ({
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

export const LabeledInput = ({
  id,
  label,
  value,
  placeholder,
  description,
  onChange,
}: {
  id: string
  label: string
  value: string
  placeholder: string
  description?: ReactNode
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
    {description}
  </Box>
)

export const SubjectPreview = ({
  subject,
  children,
}: {
  subject: string
  children: ReactNode
}) => (
  <Box
    paddingHorizontal="m"
    paddingVertical="s"
    borderRadius="m"
    backgroundColor="background-secondary"
    overflow="hidden"
  >
    <Text variant="caption" monospace truncate title={subject || undefined}>
      {children}
    </Text>
  </Box>
)
