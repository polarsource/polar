import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { MerchantMark } from '../graphics/FeatureMarks'
import { Band, Heading, MoreLink } from './kit'

const COVERED = [
  {
    title: 'Capture',
    desc: 'The correct rate at checkout for the customer’s location and tax status, including reverse charge for EU B2B.',
  },
  {
    title: 'Remittance',
    desc: 'Sales tax filed and paid to the relevant authorities on the cadence they require.',
  },
  {
    title: 'Registrations',
    desc: 'EU OSS VAT, UK VAT and US state registrations, with new ones added as volume crosses thresholds.',
  },
  {
    title: 'Invoices and receipts',
    desc: 'Every order produces a tax-correct invoice the customer can hand to their accountant.',
  },
  {
    title: 'Refunds and disputes',
    desc: 'Refunds adjust the tax line automatically. Disputes are managed end to end.',
  },
]

/**
 * What being the merchant of record covers: the claim and a globe on the left, and on the right the chain Polar
 * takes on, drawn as one line from the moment money is captured to the moment it is settled.
 */
export const MerchantOfRecord = () => (
  <Band id="merchant-of-record">
    <Grid
      templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
      gap={{ base: '3xl', lg: 'l' }}
      alignItems="stretch"
    >
      <Box flexDirection="column" justifyContent="between" rowGap="3xl">
        <Heading
          title="Sell globally"
          subtitle="without the tax compliance"
          description="Tax compliance is more than charging the right rate at checkout. Polar takes the full chain, from the moment money is captured to the moment it’s remitted."
          actions={
            <MoreLink
              href="/features/merchant-of-record"
              label="More on merchant of record"
            />
          }
        />
        <div className="-mb-10 -ml-12 hidden size-88 lg:block">
          <MerchantMark />
        </div>
      </Box>
      <Box as="ol" flexDirection="column">
        {COVERED.map((item, index) => (
          <Box
            as="li"
            key={item.title}
            display="grid"
            gridTemplateColumns="auto 1fr"
            columnGap="xl"
          >
            {/* the chain: a node per link, joined by a line that stops at the last one */}
            <div className="flex flex-col items-center pt-1.5">
              <div
                className={`size-3 shrink-0 rounded-full border border-gray-900 dark:border-white ${index === COVERED.length - 1 ? 'bg-gray-900 dark:bg-white' : ''}`}
              />
              {index < COVERED.length - 1 ? (
                <div className="dark:bg-polar-600 w-px flex-1 bg-gray-300" />
              ) : null}
            </div>
            <Box
              flexDirection="column"
              rowGap="xs"
              paddingBottom={index < COVERED.length - 1 ? '2xl' : 'none'}
            >
              <Box alignItems="baseline" columnGap="m">
                <Text variant="default" color="muted" tabularNums>
                  {String(index + 1).padStart(2, '0')}
                </Text>
                <Text variant="heading-xs" as="h3">
                  {item.title}
                </Text>
              </Box>
              <Text variant="body" color="muted" as="p" wrap="pretty">
                {item.desc}
              </Text>
            </Box>
          </Box>
        ))}
      </Box>
    </Grid>
  </Band>
)
