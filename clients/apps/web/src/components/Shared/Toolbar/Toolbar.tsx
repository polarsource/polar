import { type Filter } from '@/components/Shared/FilterPopover'
import { DashboardHeader } from '@/components/Layout/DashboardHeader'
import { type ReactNode } from 'react'
import { ToolbarActionsMenu, type ToolbarAction } from './ToolbarActionsMenu'
import { ToolbarFilterChips } from './ToolbarFilterChips'
import { ToolbarFilterMenu } from './ToolbarFilterMenu'

interface ToolbarProps {
  title: string
  // Everything set from the filter menu. Each one away from its default also
  // shows as a chip beside the title, ahead of the menu.
  filters: Filter[]
  // Offered while there is something to reset.
  onReset?: () => void
  // Shown in the more menu, one list per group.
  actions: ToolbarAction[][]
  // Controls that sit ahead of the filter menu.
  children?: ReactNode
}

// The bar at the top of a list page: its title, the applied filters, and the
// menus that change what is listed.
export const Toolbar = ({
  title,
  filters,
  onReset,
  actions,
  children,
}: ToolbarProps) => (
  <DashboardHeader
    title={title}
    // The menu follows the chips, in the same place whether there are any or
    // not, so applying the first filter does not close it.
    accessory={
      filters.length > 0 && (
        <>
          <ToolbarFilterChips filters={filters} />
          <ToolbarFilterMenu filters={filters} onReset={onReset} />
        </>
      )
    }
    actions={
      <>
        {children}
        <ToolbarActionsMenu groups={actions} />
      </>
    }
  />
)
