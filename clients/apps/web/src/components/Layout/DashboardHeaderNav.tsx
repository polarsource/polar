import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ReactNode } from 'react'

// A page's sections as tabs in its compact header, beside the title.
export const DashboardHeaderNav = ({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) => (
  // Set further off the title than other things beside it, as its own group.
  <Box as="nav" aria-label={label} minWidth={0} marginLeft="m">
    <Box as="ul" alignItems="center" gap="xs">
      {children}
    </Box>
  </Box>
)

export const DashboardHeaderNavItem = ({
  active = false,
  children,
}: {
  // The section shown now.
  active?: boolean
  // The link to the section; it takes the item's color and type.
  children: ReactNode
}) => (
  <Box
    as="li"
    aria-current={active ? 'page' : undefined}
    display="flex"
    flexShrink={0}
    borderRadius="full"
    paddingHorizontal="m"
    paddingVertical="xs"
    backgroundColor={
      active ? 'background-card' : { hover: 'background-secondary' }
    }
    color={
      active
        ? 'text-primary'
        : { base: 'text-secondary', hover: 'text-primary' }
    }
    transitionProperty="colors"
    transitionDuration="fast"
  >
    <Text as="span" color="inherit" wrap="nowrap">
      {children}
    </Text>
  </Box>
)
