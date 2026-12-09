import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type LucideIcon } from '@polar-sh/orbit/icons'
import { type ReactNode } from 'react'

// What a table shows in place of its rows when it has none: what would be
// here, why it's empty, and what to do about it.
export const CondensedTableEmpty = ({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon?: LucideIcon
  title: string
  // A short fragment, when the title doesn't explain itself.
  description?: ReactNode
  action?: ReactNode
}) => (
  <Box
    flexDirection="column"
    alignItems="center"
    justifyContent="center"
    rowGap="m"
    paddingVertical="3xl"
    paddingHorizontal="l"
    borderRadius="s"
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
    textAlign="center"
  >
    {Icon && (
      <Box
        alignItems="center"
        justifyContent="center"
        width={32}
        height={32}
        borderRadius="s"
        borderWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
        backgroundColor="background-card"
        color="text-tertiary"
      >
        <Icon size={16} aria-hidden />
      </Box>
    )}
    <Box flexDirection="column" alignItems="center" rowGap="xs">
      <Text>{title}</Text>
      {description && <Text color="text-secondary">{description}</Text>}
    </Box>
    {action}
  </Box>
)
