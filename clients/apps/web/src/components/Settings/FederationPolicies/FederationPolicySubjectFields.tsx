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

export const SubjectError = ({
  id,
  children,
}: {
  id?: string
  children?: string
}) =>
  children && (
    <Text id={id} color="danger" role="alert">
      {children}
    </Text>
  )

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
    <SubjectError id={`${id}-error`}>{error}</SubjectError>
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
