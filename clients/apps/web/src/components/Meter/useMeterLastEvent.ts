import { useMetersActivity } from '@/hooks/queries/meters'
import { schemas } from '@polar-sh/client'

// The last event the meter received: undefined while loading, null when it
// has never had one.
export const useMeterLastEvent = (meter: schemas['Meter']) => {
  const { data: activity } = useMetersActivity([meter.id])
  return activity ? (activity[meter.id] ?? null) : undefined
}
