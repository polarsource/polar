import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Info, Layers2, Users } from '@polar-sh/orbit/icons'
import { ScopeNote } from './importScopeCopy'

const ICONS = { info: Info, merge: Layers2, buyers: Users }

export function ImportScopeNotes({ notes }: { notes: ScopeNote[] }) {
  return (
    <Box flexDirection="column" rowGap="s">
      {notes.map(({ icon, title, body }) => {
        const Icon = ICONS[icon]
        return (
          <Box
            key={title}
            alignItems="start"
            columnGap="s"
            padding="m"
            borderRadius="m"
            backgroundColor="background-secondary"
          >
            <Box color="text-secondary" display="inline-flex" paddingTop="xs">
              <Icon size={16} />
            </Box>
            <Box flexDirection="column" rowGap="xs">
              <Text fontSize={1} lineHeight="snug" fontWeight="medium">
                {title}
              </Text>
              <Text fontSize={1} lineHeight="snug" color="text-secondary">
                {body}
              </Text>
            </Box>
          </Box>
        )
      })}
    </Box>
  )
}
