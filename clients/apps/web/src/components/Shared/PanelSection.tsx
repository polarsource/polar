import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ReactNode } from 'react'

// A titled group in a details panel.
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
    <Text color="muted">{title}</Text>
    {children}
  </Box>
)

// One line in a section: what it is on the left, a muted note on the right.
export const PanelLine = ({
  children,
  aside,
}: {
  children: ReactNode
  aside: ReactNode
}) => (
  <Box alignItems="center" justifyContent="between" gap="m" minWidth={0}>
    <Box minWidth={0}>{children}</Box>
    <Box flexShrink={0} minWidth={0} maxWidth="60%">
      <Text color="muted" tabularNums truncate>
        {aside}
      </Text>
    </Box>
  </Box>
)
