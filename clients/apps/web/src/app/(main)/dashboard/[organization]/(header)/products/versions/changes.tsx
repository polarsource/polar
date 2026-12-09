import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

export const kinds = [
  { change: 'added', glyph: '+', color: 'text-success' },
  { change: 'changed', glyph: '~', color: 'text-secondary' },
  { change: 'removed', glyph: '-', color: 'text-danger' },
] as const

// What a version added, changed and removed, as `+2 ~1 -1`, leaving out
// what it didn't touch.
export const ChangeCounts = ({ catalog }: { catalog: schemas['Catalog'] }) => (
  <Box as="span" display="flex" columnGap="s">
    {kinds.map(({ change, glyph, color }) => {
      const count = catalog.changes[`${change}_count`]
      if (!count) return null
      return (
        <Box key={change} as="span" color={color} title={`${count} ${change}`}>
          <Text
            as="span"
            color="inherit"
            fontSize={1}
            lineHeight="snug"
            fontVariantNumeric="tabular-nums"
          >
            {glyph}
            {count}
          </Text>
        </Box>
      )
    })}
  </Box>
)
