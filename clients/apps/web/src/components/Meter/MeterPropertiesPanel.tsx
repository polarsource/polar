'use client'

import { PopupSideProvider } from '@/components/Shared/PopupSide'
import { useMeter } from '@/hooks/queries/meters'
import { schemas } from '@polar-sh/client'
import { MeterProperties } from './MeterProperties'
import { useMeterLastEvent } from './useMeterLastEvent'

// The meter's properties as a surface of their own, beside the main card on
// wide screens. Narrower ones show them inside the page instead.
export const MeterPropertiesPanel = ({
  organization,
  meter: initialMeter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) => {
  const { data: meter = initialMeter } = useMeter(initialMeter.id, {
    initialData: initialMeter,
  })
  const lastEvent = useMeterLastEvent(meter)
  return (
    <aside className="dark:bg-polar-900 dark:border-polar-800 hidden w-[296px] shrink-0 flex-col overflow-y-auto rounded-2xl border border-gray-200 bg-white shadow-xs 2xl:flex">
      <PopupSideProvider side="left">
        <MeterProperties
          organization={organization}
          meter={meter}
          lastEvent={lastEvent}
        />
      </PopupSideProvider>
    </aside>
  )
}
