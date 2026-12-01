'use client'

import { useMeter } from '@/hooks/queries/meters'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { type ReactNode } from 'react'
import { DashboardPageContent } from '@/components/Layout/DashboardHeader'
import { MeterHeader } from './MeterHeader'
import { MeterSentence } from './MeterSentence'
import { MeterSubnav } from './MeterSubnav'
import { MeterVersionBanner } from './MeterVersionBanner'

// What every section of a meter shares: its name and actions, and the way
// between the sections.
export const MeterPageShell = ({
  organization,
  meter: initialMeter,
  children,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
  children: (meter: schemas['Meter']) => ReactNode
}) => {
  const { data: meter = initialMeter } = useMeter(initialMeter.id, {
    initialData: initialMeter,
  })
  return (
    <Box flexDirection="column" width="100%" paddingBottom="3xl">
      <MeterHeader organization={organization} meter={meter} />
      <DashboardPageContent>
        <Box flexDirection="column" rowGap="xl" paddingTop="l">
          <MeterSentence meter={meter} />
          <MeterSubnav organization={organization} meter={meter} />
          <MeterVersionBanner organization={organization} meter={meter} />
          {children(meter)}
        </Box>
      </DashboardPageContent>
    </Box>
  )
}
