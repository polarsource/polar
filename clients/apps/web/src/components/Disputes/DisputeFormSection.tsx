import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { ReactNode } from 'react'

export const DisputeFormSection = ({
  title,
  description,
  children,
}: {
  title: string
  description?: ReactNode
  children: ReactNode
}) => (
  <Box
    as="section"
    flexDirection="column"
    rowGap="xl"
    borderTopWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
    paddingTop="2xl"
  >
    <Box flexDirection="column" rowGap="xs">
      <Text variant="heading-xxs" as="h3">
        {title}
      </Text>
      {description && <Text color="muted">{description}</Text>}
    </Box>
    {children}
  </Box>
)

export const DisputeFormField = ({
  label,
  description,
  children,
}: {
  label: string
  description?: ReactNode
  children: ReactNode
}) => (
  <Box flexDirection="column" rowGap="s">
    <Box flexDirection="column" rowGap="xs">
      <Text weight="medium">{label}</Text>
      {description && (
        <Text variant="caption" color="muted">
          {description}
        </Text>
      )}
    </Box>
    {children}
  </Box>
)
