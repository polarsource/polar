import { Grid } from '@polar-sh/orbit'
import { Heading, Section } from '../home/kit'
import { Plate } from '../home/Plate'

const PILLARS = [
  {
    title: 'Usage metering',
    desc: 'Every token, agent run and GPU second streams into live meters, priced and ready to bill the moment it happens.',
    docs: '/docs/concepts/usage',
    image: {
      src: '/assets/landing/platform/ruler.webp',
      alt: 'A close view of a dark ruler engraved Metered Usage in front of a payment card, with printed usage receipts curling around them',
    },
  },
  {
    title: 'Checkout',
    desc: 'A hosted checkout that converts out of the box. Localized currencies, sales tax included, one link to start selling.',
    docs: '/docs/features/checkout/session',
    image: {
      src: '/assets/landing/platform/checkout.webp',
      alt: 'A dark payment card balanced on one corner on a lit pedestal',
    },
  },
  {
    title: 'Payouts',
    desc: 'Revenue settles to your bank account on your schedule. Sales tax already collected, remitted and off your plate.',
    docs: '/docs/features/finance/payouts',
    image: {
      src: '/assets/landing/platform/payouts.webp',
      alt: 'A fan of dark sheets, each printed with a payout amount and the date it was paid',
    },
  },
]

export const Platform = () => (
  <Section id="platform-overview">
    <Heading
      center
      title="The brains of a finance team"
      subtitle="in the body of an API"
      description="Polar meters your usage, runs your subscriptions & invoicing, and sells to your customers as merchant of record. One integration, from first event to payout."
    />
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
