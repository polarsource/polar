import { StatusLabel } from '@/components/Shared/StatusIcon'
import {
  getDisputeReasonDisplay,
  getDisputeReasonExplanation,
} from '@/utils/dispute'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

export const DisputeRespondTitle = ({ reason }: { reason: string | null }) => (
  <Box flexDirection="column" rowGap="l">
    <Heading level={2} size="xs">
      Counter dispute
    </Heading>
    <Box flexDirection="column" rowGap="xs">
      {reason && (
        <StatusLabel
          shape="alert"
          tone="yellow"
          label={getDisputeReasonDisplay(reason)}
        />
      )}
      <Text color="text-secondary">{getDisputeReasonExplanation(reason)}</Text>
    </Box>
  </Box>
)
