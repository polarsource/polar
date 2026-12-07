import { Grid } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Heading, Section } from '../home/kit'
import { Plate } from '../home/Plate'

const PILLARS = [
  {
    title: 'Usage metering',
    desc: 'Every token, agent run and GPU second streams into live meters, priced and ready to bill the moment it happens.',
    docs: '/docs/concepts/usage',
    image: {
      src: '/assets/landing/platform/metering-plate.webp',
      alt: 'A dark triangular scale ruler lit from the side, its engraved markings catching the light',
    },
  },
  {
    title: 'Global payments',
    desc: 'Accept cards and wallets from customers worldwide. Localized currencies, sales tax included, one link to start selling.',
    docs: '/docs/features/checkout/session',
    image: {
      src: '/assets/landing/platform/checkout-plate.webp',
      alt: 'A dark payment card balanced on one corner on a lit pedestal',
    },
  },
  {
    title: 'On-demand payouts',
    desc: 'Withdraw your balance to your bank account whenever you want. Sales tax already collected, remitted and off your plate.',
    docs: '/docs/features/finance/payouts',
    image: {
      src: '/assets/landing/platform/payouts-plate.webp',
      alt: 'A fan of dark sheets, each printed with a payout amount and the date it was paid',
    },
  },
]

export const Platform = () => (
  <Section id="platform-overview" close>
    <Box
      flexDirection="column"
      alignItems="center"
      paddingBottom={{ base: 'l', md: '2xl' }}
    >
      <Heading
        center
        large
        title="Usage in, revenue out"
        subtitle="Polar runs everything in between"
        description="Polar meters what your customers use, collects payment worldwide as merchant of record, and pays out to your bank account when you ask."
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
      {PILLARS.map((pillar) => (
        <Plate
          key={pillar.title}
          title={pillar.title}
          desc={pillar.desc}
          href={pillar.docs}
          image={pillar.image}
        />
      ))}
    </Grid>
  </Section>
)
