'use client'

import { MeterAwaitingEvents } from '@/components/Meter/MeterAwaitingEvents'
import { MeterCustomersTable } from '@/components/Meter/MeterCustomersTable'
import { MeterPageShell } from '@/components/Meter/MeterPageShell'
import { MeterProperties } from '@/components/Meter/MeterProperties'
import { MeterRecentEvents } from '@/components/Meter/MeterRecentEvents'
import { MeterUsageChart } from '@/components/Meter/MeterUsageChart'
import { useMeterLastEvent } from '@/components/Meter/useMeterLastEvent'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'

const Overview = ({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) => {
  const lastEvent = useMeterLastEvent(meter)
  return (
    <Box flexDirection="column" rowGap="3xl" paddingTop="s">
      {lastEvent === null ? (
        <MeterAwaitingEvents meter={meter} />
      ) : (
        <>
          <MeterUsageChart meter={meter} />
          <MeterCustomersTable
            organization={organization}
            meter={meter}
            preview
          />
          <MeterRecentEvents
            organization={organization}
            meter={meter}
            preview
          />
        </>
      )}
      {/* Wide screens show these in a panel of their own beside the page. */}
      <div className="2xl:hidden">
        <Box
          flexDirection="column"
          borderRadius="l"
          borderWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
        >
          <MeterProperties
            organization={organization}
            meter={meter}
            lastEvent={lastEvent}
          />
        </Box>
      </div>
    </Box>
  )
}

export default function MeterDetailPage({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) {
  return (
    <MeterPageShell organization={organization} meter={meter}>
      {(meter) => <Overview organization={organization} meter={meter} />}
    </MeterPageShell>
  )
}
