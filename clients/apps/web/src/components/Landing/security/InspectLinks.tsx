import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowOutwardOutlined } from '@polar-sh/orbit/icons'

const LINKS = [
  {
    title: 'Open source',
    description:
      'Apache 2.0. The code that meters usage and calculates invoices is public.',
    href: 'https://github.com/polarsource/polar',
  },
  {
    title: 'Service status',
    description: 'Uptime and incident history, published as it happens.',
    href: 'https://status.polar.sh',
  },
  {
    title: 'Vulnerability reports',
    description:
      'Report through a GitHub Security Advisory. Scope and testing rules are in the docs.',
    href: '/docs/security',
  },
  {
    title: 'A way out',
    description:
      'Customers and saved payment methods can move to another provider if you leave.',
    href: '/docs/migrate-away',
  },
]

export const InspectLinks = () => (
  <Grid templateColumns={{ base: '1fr', md: 'repeat(2, 1fr)' }} gap="l">
    {LINKS.map((link) => (
      <a key={link.title} href={link.href}>
        <Box
          height="100%"
          justifyContent="between"
          columnGap="xl"
          padding="xl"
          backgroundColor={{
            base: 'background-secondary',
            hover: 'background-card',
          }}
          transitionProperty="common"
          transitionDuration="fast"
        >
          <Box flexDirection="column" rowGap="s" maxWidth="28rem">
            <Text variant="heading-xxs" as="h3">
              {link.title}
            </Text>
            <Text variant="body" as="p" color="muted" wrap="pretty">
              {link.description}
            </Text>
          </Box>
          <Text variant="heading-xxs" as="span" color="muted">
            <ArrowOutwardOutlined fontSize="inherit" />
          </Text>
        </Box>
      </a>
    ))}
  </Grid>
)
