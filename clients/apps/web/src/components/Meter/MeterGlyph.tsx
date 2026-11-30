import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { AGGREGATION_ICONS } from './meterDefinition'

// The meter's aggregation as an icon on a small tile.
export const MeterGlyph = ({
  aggregation,
  size = 'm',
}: {
  aggregation: schemas['Meter']['aggregation']
  size?: 'm' | 'l'
}) => {
  const Icon = AGGREGATION_ICONS[aggregation.func]
  const dimension = size === 'l' ? 32 : 24
  return (
    <Box
      flexShrink={0}
      width={dimension}
      height={dimension}
      alignItems="center"
      justifyContent="center"
      borderRadius="s"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      backgroundColor="background-secondary"
      color="text-secondary"
    >
      <Icon className={size === 'l' ? 'size-4' : 'size-3.5'} />
    </Box>
  )
}
