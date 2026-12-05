import { DocsLink } from '../integrate/DocsLink'
import { QuickstartFigure } from '../integrate/Quickstart'
import { Heading, Section } from './kit'

/** How much work it is to start: three commands, and the agent does the rest. */
export const Agents = () => (
  <Section id="agents">
    <Heading
      title="Billing, set up by your agent"
      subtitle="Three commands from install to checkout"
      description="Install the Polar CLI, let it give your coding agent the Polar MCP server and skills, then ask for billing. The agent signs you up, creates the products and wires checkout and webhooks with the SDK."
      actions={<DocsLink href="/integrate" label="Explore integrations" />}
    />
    <QuickstartFigure base="/integrate" />
  </Section>
)
