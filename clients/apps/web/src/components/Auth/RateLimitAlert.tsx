import { Alert, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

const formatCountdown = (seconds: number) => {
  const minutes = String(Math.floor(seconds / 60)).padStart(2, '0')
  const rest = String(seconds % 60).padStart(2, '0')
  return `${minutes}:${rest}`
}

export const RateLimitAlert = ({ secondsLeft }: { secondsLeft: number }) => (
  <Box width="100%">
    <Alert
      variant="warning"
      title="Too many attempts"
      description={
        <>
          Try again in{' '}
          <Text as="span" color="muted" tabularNums>
            {formatCountdown(secondsLeft)}
          </Text>
          .
        </>
      }
    />
  </Box>
)
