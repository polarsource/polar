import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

type Audit = {
  name: string
  status: string
  tone: 'warning' | 'success'
  description: string
}

const AUDITS: Audit[] = [
  {
    name: 'SOC 2 Type I',
    status: 'Audit in progress',
    tone: 'warning',
    description: 'The report will be available on request once it is issued.',
  },
  {
    name: 'ISO 27001',
    status: 'Audit in progress',
    tone: 'warning',
    description:
      'The certificate will be available on request once it is issued.',
  },
  {
    name: 'PCI DSS Level 1',
    status: 'Through Stripe',
    tone: 'success',
    description: 'Card details are collected and stored by Stripe.',
  },
]

export const AuditBoard = () => (
  <Grid templateColumns={{ base: '1fr', md: 'repeat(3, 1fr)' }} gap="l">
    {AUDITS.map((audit) => (
      <Box
        key={audit.name}
        flexDirection="column"
        justifyContent="between"
        rowGap="4xl"
        padding="xl"
        backgroundColor="background-secondary"
      >
        <Box alignItems="center" columnGap="s">
          <Text variant="body" as="span" color={audit.tone} aria-hidden>
            ●
          </Text>
          <Text variant="body" as="p" color="muted">
            {audit.status}
          </Text>
        </Box>
        <Box flexDirection="column" rowGap="s">
          <Text variant="heading-s" as="h3">
            {audit.name}
          </Text>
          <Text variant="body" as="p" color="muted" wrap="pretty">
            {audit.description}
          </Text>
        </Box>
      </Box>
    ))}
  </Grid>
)
