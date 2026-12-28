'use client'

import { MeterCustomersTable } from '@/components/Meter/MeterCustomersTable'
import { schemas } from '@polar-sh/client'
import { MeterPageShell } from './MeterPageShell'

// Every customer of a meter, on a page of its own under it.
export const MeterSubpage = ({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) => (
  <MeterPageShell organization={organization} meter={meter}>
    {(meter) => (
      <MeterCustomersTable organization={organization} meter={meter} />
    )}
  </MeterPageShell>
)
