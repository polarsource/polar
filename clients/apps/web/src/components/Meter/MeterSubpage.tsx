'use client'

import { MeterCustomersTable } from '@/components/Meter/MeterCustomersTable'
import { MeterRecentEvents } from '@/components/Meter/MeterRecentEvents'
import { schemas } from '@polar-sh/client'
import { MeterPageShell } from './MeterPageShell'

// Everything in one of a meter's sections, on a page of its own under it.
export const MeterSubpage = ({
  organization,
  meter,
  section,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
  section: 'customers' | 'events'
}) => (
  <MeterPageShell organization={organization} meter={meter}>
    {(meter) =>
      section === 'customers' ? (
        <MeterCustomersTable organization={organization} meter={meter} />
      ) : (
        <MeterRecentEvents organization={organization} meter={meter} />
      )
    }
  </MeterPageShell>
)
