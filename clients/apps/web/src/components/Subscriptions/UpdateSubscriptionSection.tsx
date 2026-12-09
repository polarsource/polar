import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { ReactNode } from 'react'

export const UpdateSubscriptionSection = ({
  title,
  description,
  divider = false,
  children,
}: {
  // Left out where the fields' own labels already say what the section is.
  title?: string
  description?: string
  divider?: boolean
  children: ReactNode
}) => (
  <Box
    as="section"
    flexDirection="column"
    rowGap="l"
    borderTopWidth={divider ? 1 : undefined}
    borderStyle={divider ? 'solid' : undefined}
    borderColor={divider ? 'border-primary' : undefined}
    paddingTop={divider ? '2xl' : undefined}
  >
    {title && (
      <Box flexDirection="column" rowGap="xs">
        <Text fontWeight="medium" as="h3">
          {title}
        </Text>
        {description && (
          <Text fontSize={1} lineHeight="snug" color="text-secondary">
            {description}
          </Text>
        )}
      </Box>
    )}
    {children}
  </Box>
)
