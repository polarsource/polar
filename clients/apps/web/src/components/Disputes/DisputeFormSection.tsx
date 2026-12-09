import { Text, Heading } from '@polar-sh/orbit'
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
      <Heading level={3} size="xxs">
        {title}
      </Heading>
      {description && <Text color="text-secondary">{description}</Text>}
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
      <Text fontWeight="medium">{label}</Text>
      {description && (
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          {description}
        </Text>
      )}
    </Box>
    {children}
  </Box>
)
