import { Button, InlineModalHeader, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import CopyToClipboardInput from '@polar-sh/ui/components/atoms/CopyToClipboardInput'

export function WebhookSecret({
  secret,
  hide,
}: {
  secret: string
  hide: () => void
}) {
  return (
    <>
      <InlineModalHeader hide={hide}>
        <Text as="h2" variant="heading-s">
          Save your webhook secret
        </Text>
      </InlineModalHeader>
      <Box flexDirection="column" rowGap="m" padding="xl">
        <Text>
          Copy this signing secret and store it securely on your server. You
          won&rsquo;t be able to see it again after closing this window.
        </Text>
        <CopyToClipboardInput
          value={secret}
          variant="mono"
          ariaLabel="Webhook signing secret"
          buttonLabel="Copy Secret"
        />
        <Box justifyContent="end">
          <Button onClick={hide}>Done</Button>
        </Box>
      </Box>
    </>
  )
}
