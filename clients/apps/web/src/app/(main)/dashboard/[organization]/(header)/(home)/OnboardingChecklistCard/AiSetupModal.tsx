'use client'

import { toast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { usePostHog } from '@/hooks/posthog'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { buildAiSetupPrompt } from './aiSetupPrompt'

interface Props {
  organization: schemas['Organization']
  hide: () => void
  canManageOrganization: boolean
}

export const AiSetupModalContent = ({
  organization,
  hide,
  canManageOrganization,
}: Props) => {
  const safeCopy = useSafeCopy(toast)
  const posthog = usePostHog()
  const prompt = buildAiSetupPrompt(organization)

  const copyPrompt = async () => {
    posthog.capture('dashboard:onboarding:ai_setup_prompt:click', {
      organization: organization.id,
    })
    await safeCopy(prompt)
    toast({
      title: 'Setup prompt copied',
      description: 'Paste it into the agent of your choice.',
    })
  }

  return (
    <Box flexDirection="column">
      <Box paddingTop="xl" paddingHorizontal="xl">
        <Heading level={6} size="xxs">
          Set up Polar with your coding agent
        </Heading>
      </Box>
      <Box flexDirection="column" rowGap="l" padding="xl">
        <Text color="text-secondary">
          Run this prompt in your project with any coding agent. It points the
          agent at the Polar setup skill, which installs the Polar CLI, adds
          checkout and webhooks to your app and creates a first product to test
          with.
        </Text>
        {!canManageOrganization && (
          <Alert
            variant="info"
            title="You'll need an admin for two steps"
            description="Creating the access token and the webhook endpoint requires owner or admin permissions."
          />
        )}
        <Box
          display="block"
          maxHeight={360}
          overflow="auto"
          borderRadius="m"
          borderWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
          backgroundColor="background-secondary"
          padding="l"
        >
          <pre className="font-mono text-xs whitespace-pre-wrap">{prompt}</pre>
        </Box>
        <Box justifyContent="end" columnGap="m">
          <Button variant="secondary" onClick={hide}>
            Close
          </Button>
          <Button onClick={copyPrompt}>Copy prompt</Button>
        </Box>
      </Box>
    </Box>
  )
}
