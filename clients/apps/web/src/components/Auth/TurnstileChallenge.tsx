import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { RefObject } from 'react'

export const TurnstileChallenge = ({
  containerRef,
  interactionRequired,
}: {
  containerRef: RefObject<HTMLDivElement | null>
  interactionRequired: boolean
}) => (
  <Box
    flexDirection="column"
    rowGap={interactionRequired ? 's' : 'none'}
    paddingVertical={interactionRequired ? 's' : 'none'}
  >
    <Box role="status">
      {interactionRequired ? (
        <Text>Tick the box below to continue.</Text>
      ) : null}
    </Box>
    <div ref={containerRef} />
  </Box>
)
