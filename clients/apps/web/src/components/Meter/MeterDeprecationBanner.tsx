import { schemas } from '@polar-sh/client'
import { Alert } from '@polar-sh/orbit'
import { isUniqueMeter } from './uniqueMeters'

export const MeterDeprecationBanner = ({
  meter,
}: {
  meter: schemas['Meter']
}) => {
  if (!isUniqueMeter(meter)) {
    return null
  }

  return (
    <Alert
      variant="warning"
      title="Unique aggregation meters are deprecated"
      description="This meter can't be used for new meter credits or metered prices. Existing ones keep working."
    />
  )
}
