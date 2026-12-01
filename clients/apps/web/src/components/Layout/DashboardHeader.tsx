import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { Fragment, type ReactNode } from 'react'

export interface DashboardBreadcrumb {
  label: string
  href: string
}

export interface DashboardHeaderProps {
  title: ReactNode
  // The pages above this one, outermost first, each a way back.
  parents?: DashboardBreadcrumb[]
  // Right beside the title: filters, a menu or a mark of the page's own.
  accessory?: ReactNode
  // At the far right: what the page does.
  actions?: ReactNode
}

// The compact bar at the top of a page: where it sits, its title, and what
// goes with it, in one row along the card's top edge.
export const DashboardHeader = ({
  title,
  parents = [],
  accessory,
  actions,
}: DashboardHeaderProps) => (
  <Box
    alignItems="center"
    justifyContent="between"
    gap="l"
    width="100%"
    px="l"
    py="m"
    borderBottomWidth={1}
    borderStyle="solid"
    borderColor="border-secondary"
  >
    <Box alignItems="center" columnGap="l" minWidth={0} minHeight={32}>
      <Box as="nav" alignItems="center" gap="xs" minWidth={0}>
        {parents.map((parent) => (
          <Fragment key={parent.href}>
            <Link href={parent.href} className="shrink-0">
              <Box color={{ base: 'text-secondary', hover: 'text-primary' }}>
                <Text color="inherit" wrap="nowrap">
                  {parent.label}
                </Text>
              </Box>
            </Link>
            <Box color="text-tertiary" flexShrink={0}>
              <ChevronRight className="size-3.5" />
            </Box>
          </Fragment>
        ))}
        {typeof title === 'string' ? (
          <Text as="h1" truncate>
            {title}
          </Text>
        ) : (
          title
        )}
      </Box>
      {accessory && (
        <Box alignItems="center" gap="s" minWidth={0}>
          {accessory}
        </Box>
      )}
    </Box>
    {actions && (
      <Box alignItems="center" gap="s" flexShrink={0}>
        {actions}
      </Box>
    )}
  </Box>
)

// What sits below a compact header in a card without padding of its own:
// the dashboard's usual padding and width.
export const DashboardPageContent = ({ children }: { children: ReactNode }) => (
  <div className="mx-auto flex w-full max-w-(--breakpoint-xl) flex-col px-4 md:px-8">
    {children}
  </div>
)
