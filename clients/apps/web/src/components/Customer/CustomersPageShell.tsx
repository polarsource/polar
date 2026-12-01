'use client'

import {
  DashboardHeader,
  DashboardPageContent,
} from '@/components/Layout/DashboardHeader'
import { CHART_RANGES, ChartRange } from '@/utils/metrics'
import { schemas } from '@polar-sh/client'
import { SegmentedControl } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { PropsWithChildren } from 'react'
import { CustomersSubnav } from './CustomersSubnav'

interface CustomersPageShellProps extends PropsWithChildren {
  organization: schemas['Organization']
  range?: ChartRange
  onRangeChange?: (range: ChartRange) => void
}

export const CustomersPageShell = ({
  organization,
  range,
  onRangeChange,
  children,
}: CustomersPageShellProps) => (
  <Box flexDirection="column" width="100%" paddingBottom="3xl">
    <DashboardHeader
      title="Customers"
      accessory={<CustomersSubnav organization={organization} />}
      actions={
        range && onRangeChange ? (
          <SegmentedControl
            size="sm"
            options={(
              Object.entries(CHART_RANGES) as [ChartRange, string][]
            ).map(([value, label]) => ({ value, label }))}
            value={range}
            onChange={onRangeChange}
          />
        ) : undefined
      }
    />
    <DashboardPageContent>
      <Box flexDirection="column" paddingTop="2xl">
        {children}
      </Box>
    </DashboardPageContent>
  </Box>
)
