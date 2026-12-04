import { StatusLabel } from '@/components/Shared/StatusIcon'
import {
  getDisputeReasonDisplay,
  getDisputeReasonExplanation,
} from '@/utils/dispute'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

export const DisputeRespondTitle = ({ reason }: { reason: string | null }) => (
  <Box flexDirection="column" rowGap="l">
    <Text variant="heading-xs" as="h2">
      Counter dispute
    </Text>
    <Box flexDirection="column" rowGap="xs">
      {reason && (
        <StatusLabel
          shape="alert"
          tone="yellow"
          label={getDisputeReasonDisplay(reason)}
        />
      )}
      <Text color="muted">
        {getDisputeReasonExplanation(reason)} Use this form to show why
        that&apos;s incorrect.
      </Text>
    </Box>
  </Box>
)
