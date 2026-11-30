import { useMetersActivity } from '@/hooks/queries/meters'
import { schemas } from '@polar-sh/client'

// The last event the meter received: undefined while loading, null when it
// has never had one, which keeps it checking until it does.
export const useMeterLastEvent = (meter: schemas['Meter']) => {
  const { data: activity } = useMetersActivity([meter.id], {
    pollUntilEvent: true,
  })
  return activity ? (activity[meter.id] ?? null) : undefined
}
