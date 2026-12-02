import { schemas } from '@polar-sh/client'

export const isUniqueMeter = (meter: schemas['Meter']) =>
  meter.aggregation.func === 'unique'

export const isMeterSelectableForNewUsage = (
  meter: schemas['Meter'],
  currentMeterId: string | null | undefined,
) => !isUniqueMeter(meter) || meter.id === currentMeterId
