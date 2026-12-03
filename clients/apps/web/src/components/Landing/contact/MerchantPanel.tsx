import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { ActionCard, PanelSection } from './PanelSection'

export const MerchantPanel = () => (
  <Box flexDirection="column" rowGap={{ base: '3xl', md: '4xl' }}>
    <PanelSection
      title="Get help from your dashboard"
      description="Questions sent from the dashboard include your organization’s details, so we can answer without back-and-forth. Paid plans are prioritized."
    >
      <ActionCard
        title="Ask Polar support"
        description="Click Support at the bottom of the dashboard sidebar. You get an instant answer from the docs, and can send it to our team as a question, bug or feedback if that doesn’t solve it."
        action={
          <Link href="/dashboard">
            <Button>Open dashboard</Button>
          </Link>
        }
      />
      <ActionCard
        title="Account review or appeal"
        description="Reviews and appeals are handled in Finance → Account. The review team replies there, and emailing support doesn’t speed it up."
        action={
          <a
            href="https://polar.sh/docs/merchant-of-record/account-reviews"
            rel="noopener noreferrer"
          >
            <Button variant="secondary">How reviews work</Button>
          </a>
        }
      />
    </PanelSection>

    <PanelSection title="Find answers yourself">
      <ActionCard
        title="Documentation"
        description="Setup guides, API reference and policies. Your agent can search them too, through the Polar MCP server."
        action={
          <a href="https://polar.sh/docs" rel="noopener noreferrer">
            <Button variant="secondary">Read the docs</Button>
          </a>
        }
      />
      <ActionCard
        title="Service status"
        description="Check for ongoing incidents before reporting an outage."
        action={
          <a href="https://status.polar.sh" rel="noopener noreferrer">
            <Button variant="secondary">View status</Button>
          </a>
        }
      />
    </PanelSection>

    <PanelSection title="Can’t sign in?">
      <Text variant="body" color="muted" wrap="pretty">
        If you&apos;ve lost access to your account, email{' '}
        <a href="mailto:support@polar.sh" className="underline">
          support@polar.sh
        </a>{' '}
        from the address you signed up with, and include your organization name.
      </Text>
    </PanelSection>
  </Box>
)
