import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ReactNode } from 'react'

// A titled group in a meter's details panel.
export const PanelSection = ({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) => (
  <Box
    flexDirection="column"
    rowGap="s"
    paddingHorizontal="l"
    paddingVertical="l"
    borderTopWidth={1}
    borderStyle="solid"
    borderColor="border-secondary"
  >
    <Text variant="caption" color="muted">
      {title}
    </Text>
    {children}
  </Box>
)
