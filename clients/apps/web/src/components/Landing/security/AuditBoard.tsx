import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { HourglassEmptyOutlined, LockOutlined } from '@polar-sh/orbit/icons'
import { Seal, type SealKind } from './Seal'

/** `crop` trims the blank margin around an icon, so it lines up with the text above it. */
const STATUSES = {
  auditing: {
    label: 'Audit in progress',
    Icon: HourglassEmptyOutlined,
    crop: '6 2 12 20',
  },
  stripe: { label: 'Through Stripe', Icon: LockOutlined, crop: '4 1 16 21' },
}

type Standard = {
  name: string
  seal: SealKind
  description: string
  status?: keyof typeof STATUSES
}

const STANDARDS: Standard[] = [
  {
    name: 'SOC 2 Type I',
    seal: 'soc',
    status: 'auditing',
    description: 'The report will be available on request once it is issued.',
  },
  {
    name: 'ISO/IEC 27001:2022',
    seal: 'iso',
    status: 'auditing',
    description:
      'The certificate will be available on request once it is issued.',
  },
  {
    name: 'PCI DSS Level 1',
    seal: 'pci',
    status: 'stripe',
    description: 'Card details are collected and stored by Stripe.',
  },
  {
    name: 'GDPR',
    seal: 'gdpr',
    description:
      'Export or anonymize a customer’s personal data when they ask for it.',
  },
]

const Status = ({ status }: { status: keyof typeof STATUSES }) => {
  const { label, Icon, crop } = STATUSES[status]
  return (
    <Box alignItems="center" columnGap="s" paddingTop="s" color="text-primary">
      <Icon viewBox={crop} sx={{ width: 'auto', height: 14 }} aria-hidden />
      <Text variant="body" as="p">
        {label}
      </Text>
    </Box>
  )
}

export const AuditBoard = () => (
  <Grid
    templateColumns={{
      base: '1fr',
      md: 'repeat(2, 1fr)',
      xl: 'repeat(4, 1fr)',
    }}
    borderTopWidth={1}
    borderLeftWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  >
    {STANDARDS.map((standard) => (
      <Box
        key={standard.name}
        flexDirection="column"
        justifyContent="between"
        rowGap="3xl"
        padding="xl"
        minHeight={{ base: '18rem', xl: '24rem' }}
        borderRightWidth={1}
        borderBottomWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Box flexDirection="column" rowGap="s">
          <Text variant="heading-xxs" as="h3">
            {standard.name}
          </Text>
          <Text variant="body" as="p" color="muted" wrap="pretty">
            {standard.description}
          </Text>
          {standard.status ? <Status status={standard.status} /> : null}
        </Box>
        <Box color="text-primary">
          <Seal kind={standard.seal} open={standard.status === 'auditing'} />
        </Box>
      </Box>
    ))}
  </Grid>
)
