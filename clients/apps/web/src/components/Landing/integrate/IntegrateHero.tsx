import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Button, Grid, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { BackdropPanel } from './Backdrop'
import { McpSession } from './McpSession'

const DOCS_HREF = '/docs/integrate/sdk/introduction'

export const IntegrateHero = () => (
  <Box
    as="section"
    width="100%"
    paddingTop={{ base: 'm', md: '3xl' }}
    paddingBottom={{ base: '3xl', md: '5xl' }}
    flexDirection="column"
  >
    <Grid
      templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
      gap={{ base: '3xl', lg: 'l' }}
    >
      <Box
        flexDirection="column"
        justifyContent="between"
        alignItems="start"
        rowGap="3xl"
      >
        <Box flexDirection="column" rowGap="s">
          <Heading level={1} size="m" textWrap="balance">
            Integrate Polar
          </Heading>
          <Heading as="p" size="m" color="text-secondary" textWrap="balance">
            From one prompt to production billing
          </Heading>
        </Box>
        <Box alignItems="center" columnGap="m">
          <GetStartedButton size="lg" text="Get Started" />
          <a href={DOCS_HREF}>
            <Button size="lg" variant="secondary">
              Documentation
            </Button>
          </a>
        </Box>
      </Box>
      <BackdropPanel
        src="/assets/landing/company/Polar_Flow_03_No_Logo.jpg"
        aside="MCP"
      >
        <McpSession />
      </BackdropPanel>
    </Grid>
  </Box>
)
