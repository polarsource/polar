import { Box } from '@polar-sh/orbit/Box'
import { QuickstartFigure } from '../integrate/Quickstart'
import { Heading, MoreLink, Section } from './kit'

/** How much work it is to start: three commands, and the agent does the rest. */
export const Agents = () => (
  <Section id="agents">
    <Box
      flexDirection={{ base: 'column', md: 'row' }}
      alignItems={{ base: 'start', md: 'end' }}
      justifyContent="between"
      gap="xl"
    >
      <Heading
        title="Billing, set up by your agent"
        subtitle="Three commands from install to checkout"
      />
      <MoreLink href="/integrate" label="Explore integrations" />
    </Box>
    <QuickstartFigure steps={false} />
  </Section>
)
