import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronRight } from '@polar-sh/orbit/icons'
import {
  BulkSelectionMenu,
  type BulkSelectionMenuProps,
} from '@/components/BulkActions/BulkSelectionMenu'
import { type Filter } from '@/components/Shared/FilterPopover'
import {
  ToolbarActionsMenu,
  type ToolbarAction,
} from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { ToolbarFilterChips } from '@/components/Shared/Toolbar/ToolbarFilterChips'
import { ToolbarFilterMenu } from '@/components/Shared/Toolbar/ToolbarFilterMenu'
import { ToolbarSearch } from '@/components/Shared/Toolbar/ToolbarSearch'
import Link from 'next/link'
import { type ComponentProps, type ReactNode } from 'react'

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
  // What narrows or orders the page, in a menu beside the title. Each one set
  // away from its default also shows as a chip, ahead of the menu.
  filters?: Filter[]
  // Offered in the filter menu while there is something to reset.
  onResetFilters?: () => void
  // A search field at the right, ahead of the actions.
  search?: ComponentProps<typeof ToolbarSearch>
  // A menu at the far right, one list per group.
  menu?: ToolbarAction[][]
  // While rows are picked, the header is about them: how many, beside the
  // title, and what can be done with them, in place of everything else.
  bulk?: Omit<BulkSelectionMenuProps, 'size'> & { actions: ReactNode }
}

// The compact bar at the top of a page: where it sits, its title, and what
// goes with it, in one row along the card's top edge. On a phone the row
// wraps: actions that don't fit beside the title go below it, what goes
// beside the title gets a row of its own, and only the nearest parent shows.
export const DashboardHeader = ({
  title,
  parents = [],
  accessory: givenAccessory,
  actions: givenActions,
  filters = [],
  onResetFilters,
  search,
  menu,
  bulk,
}: DashboardHeaderProps) => {
  if (bulk && bulk.count > 0) {
    return (
      <HeaderBar
        title={title}
        parents={parents}
        accessory={<BulkSelectionMenu {...bulk} size="sm" />}
        actions={bulk.actions}
      />
    )
  }
  // The menu follows the chips, in the same place whether there are any or
  // not, so applying the first filter does not close it.
  const accessory = (givenAccessory || filters.length > 0) && (
    <>
      {givenAccessory}
      {filters.length > 0 && (
        <>
          <ToolbarFilterChips filters={filters} />
          <ToolbarFilterMenu filters={filters} onReset={onResetFilters} />
        </>
      )}
    </>
  )
  const actions = (search || givenActions || menu) && (
    <>
      {search && <ToolbarSearch {...search} />}
      {givenActions}
      {menu && <ToolbarActionsMenu groups={menu} />}
    </>
  )
  return (
    <HeaderBar
      title={title}
      parents={parents}
      accessory={accessory}
      actions={actions}
    />
  )
}

const HeaderBar = ({
  title,
  parents = [],
  accessory,
  actions,
}: Pick<
  DashboardHeaderProps,
  'title' | 'parents' | 'accessory' | 'actions'
>) => {
  return (
    <Box
      display={{ base: 'flex', md: 'grid' }}
      flexWrap="wrap"
      gridTemplateColumns={{
        md: 'minmax(0, max-content) minmax(0, 1fr) auto',
      }}
      gridTemplateAreas={{ md: '"title accessory actions"' }}
      alignItems="center"
      columnGap="l"
      rowGap="s"
      width="100%"
      px={{ base: 'l', md: '2xl' }}
      py="m"
      borderBottomWidth={1}
      borderStyle="solid"
      borderColor="border-secondary"
    >
      {/* Sized by its content on a phone, so the actions wrap rather than
        squeeze it. */}
      <Box
        gridArea={{ md: 'title' }}
        flexGrow={1}
        alignItems="center"
        minWidth={{ base: 'auto', md: 0 }}
        maxWidth="100%"
        minHeight={32}
      >
        <Box as="nav" alignItems="center" gap="xs" minWidth={0}>
          {parents.map((parent, index) => (
            <Box
              key={parent.href}
              display={
                index < parents.length - 1
                  ? { base: 'none', md: 'flex' }
                  : 'flex'
              }
              alignItems="center"
              gap="xs"
              flexShrink={0}
            >
              <Link href={parent.href}>
                <Box color={{ base: 'text-secondary', hover: 'text-primary' }}>
                  <Text color="inherit" wrap="nowrap">
                    {parent.label}
                  </Text>
                </Box>
              </Link>
              <Box color="text-tertiary">
                <ChevronRight className="size-3.5" />
              </Box>
            </Box>
          ))}
          {typeof title === 'string' ? (
            <Text as="h1" truncate>
              {title}
            </Text>
          ) : (
            title
          )}
        </Box>
      </Box>
      {actions && (
        <Box gridArea={{ md: 'actions' }} marginLeft="auto" maxWidth="100%">
          {/* Full-size controls come down to the bar's height, so every page's
            bar is as tall as the next. */}
          <div className="flex flex-wrap items-center justify-end gap-2 [&_.h-10]:h-8">
            {actions}
          </div>
        </Box>
      )}
      {accessory && (
        // A row of its own on a phone, scrolling sideways rather than wrapping.
        <Box
          gridArea={{ md: 'accessory' }}
          flexBasis={{ base: '100%', md: 'auto' }}
          alignItems="center"
          gap="s"
          minWidth={0}
          overflowX={{ base: 'auto', md: 'visible' }}
        >
          {accessory}
        </Box>
      )}
    </Box>
  )
}

// What sits below a compact header in a card without padding of its own:
// the dashboard's usual padding and width, or a narrower one for a form.
export const DashboardPageContent = ({
  narrow = false,
  children,
}: {
  narrow?: boolean
  children: ReactNode
}) => (
  <div
    className={`mx-auto flex w-full flex-col px-4 md:px-8 ${narrow ? 'max-w-(--breakpoint-sm)' : 'max-w-(--breakpoint-xl)'}`}
  >
    {children}
  </div>
)

// An action in the header's far corner: a mark and a few words, quiet until
// hovered, the way a page offers what it creates.
export const DashboardHeaderAction = ({
  icon,
  href,
  external = false,
  onClick,
  disabled,
  loading,
  children,
}: {
  icon?: ReactNode
  href?: string
  // Opens in a new tab, for a link away from the dashboard.
  external?: boolean
  onClick?: () => void
  disabled?: boolean
  loading?: boolean
  children: ReactNode
}) => {
  const button = (
    <Button
      type="button"
      variant="ghost"
      className="dark:text-polar-400 dark:hover:text-polar-50 h-8 px-3 text-gray-500 hover:text-gray-900"
      wrapperClassNames="gap-x-2 [&_svg]:size-4"
      onClick={onClick}
      disabled={disabled}
      loading={loading}
    >
      {icon}
      {children}
    </Button>
  )
  if (!href) return button
  return external ? (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {button}
    </a>
  ) : (
    <Link href={href}>{button}</Link>
  )
}
