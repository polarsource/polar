import { Grid, Text, Heading as OrbitHeading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  InvoiceMark,
  RemittedMark,
  TaxEverywhereMark,
} from '../graphics/MerchantMarks'
import { Heading, MoreLink, Section } from './kit'

const COVERS = [
  {
    Mark: TaxEverywhereMark,
    title: 'The right tax everywhere',
    desc: 'The correct rate at checkout for the customer’s location and tax status, including reverse charge for EU B2B.',
  },
  {
    Mark: RemittedMark,
    title: 'Registered and remitted',
    desc: 'EU OSS VAT, UK VAT and US state registrations, filed and paid on the cadence each authority requires.',
  },
  {
    Mark: InvoiceMark,
    title: 'Invoices, refunds and disputes',
    desc: 'Every order produces a tax-correct invoice. Refunds adjust the tax line and disputes are managed end to end.',
  },
]

/** What being the merchant of record covers: the claim, the way to the feature page, and three outlined cards, each with a drawing. */
export const MerchantOfRecord = () => (
  <Section divided id="merchant-of-record">
    <Box
      flexDirection={{ base: 'column', md: 'row' }}
      alignItems={{ base: 'start', md: 'end' }}
      justifyContent="between"
      gap="xl"
    >
      <Heading title="Sell globally" subtitle="without the tax compliance" />
      <MoreLink
        href="/features/merchant-of-record"
        label="More on merchant of record"
      />
    </Box>
    <Grid
      templateColumns={{
        base: '1fr',
        md: 'repeat(2, 1fr)',
        xl: 'repeat(3, 1fr)',
      }}
      gap="2xl"
    >
      {COVERS.map(({ Mark, title, desc }) => (
        <Box key={title} flexDirection="column" rowGap="xl">
          <Box
            aspectRatio="4 / 5"
            alignItems="center"
            justifyContent="center"
            borderWidth={1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <Box display="block" width="50%" aspectRatio="1 / 1">
              <Mark />
            </Box>
          </Box>
          <Box flexDirection="column" rowGap="xs">
            <OrbitHeading level={3} size="xxs">
              {title}
            </OrbitHeading>
            <Text fontSize={3} color="text-secondary" as="p" textWrap="pretty">
              {desc}
            </Text>
          </Box>
        </Box>
      ))}
    </Grid>
  </Section>
)
