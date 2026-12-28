import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { TextRings } from '../graphics/TextRings'

/** The last word: the rings, then one line with the way in at the end of it. */
export const Closing = () => (
  <Box
    as="section"
    width="100%"
    flexDirection="column"
    alignItems="center"
    rowGap={{ base: '3xl', md: '4xl' }}
    paddingTop={{ base: '4xl', md: '5xl' }}
    paddingBottom={{ base: '3xl', md: '4xl' }}
  >
    <Box display="block" width="100%" maxWidth="56rem">
      <TextRings />
    </Box>
    <Box
      width="100%"
      flexDirection={{ base: 'column', md: 'row' }}
      alignItems={{ base: 'start', md: 'end' }}
      justifyContent="between"
      gap="2xl"
      paddingTop="3xl"
      borderTopWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Box flexDirection="column">
        <Text variant="heading-m" as="h2" wrap="balance">
          Start this afternoon
        </Text>
        <Text variant="heading-m" as="p" color="muted" wrap="balance">
          Your agent can do the setup
        </Text>
      </Box>
      <GetStartedButton size="lg" text="Get Started" />
    </Box>
  </Box>
)
