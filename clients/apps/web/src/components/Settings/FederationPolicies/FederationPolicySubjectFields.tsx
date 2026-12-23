'use client'

import { Input, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReactNode } from 'react'

export const LabeledInput = ({
  id,
  label,
  value,
  placeholder,
  description,
  error,
  onChange,
}: {
  id: string
  label: string
  value: string
  placeholder: string
  description?: ReactNode
  error?: string
  onChange: (value: string) => void
}) => (
  <Box flexDirection="column" gap="xs">
    <Text
      as="label"
      variant="title"
      htmlFor={id}
      color={error ? 'danger' : 'default'}
    >
      {label}
    </Text>
    <Input
      id={id}
      value={value}
      placeholder={placeholder}
      onChange={(event) => onChange(event.target.value)}
      autoComplete="off"
      spellCheck={false}
      aria-invalid={!!error}
      aria-describedby={error ? `${id}-error` : undefined}
    />
    {description}
    {error && (
      <Text id={`${id}-error`} color="danger" role="alert">
        {error}
      </Text>
    )}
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
    <Text
      variant="caption"
      monospace
      truncate
      color={subject ? 'default' : 'muted'}
      title={subject || undefined}
    >
      {children}
    </Text>
  </Box>
)
