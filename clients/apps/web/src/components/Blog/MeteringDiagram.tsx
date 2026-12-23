import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Figure } from './Figure'

const Place = ({ name, holds }: { name: string; holds: string[] }) => (
  <div className="dark:bg-polar-950 min-w-0 flex-1 rounded-lg bg-white p-4 md:p-6">
    <Box flexDirection="column" rowGap="s">
      <Text variant="body" as="h4">
        {name}
      </Text>
      <Box flexDirection="column">
        {holds.map((item) => (
          <Text key={item} variant="caption" color="muted" as="p">
            {item}
          </Text>
        ))}
      </Box>
    </Box>
  </div>
)

/** What passes between two places: one line towards Polar, and one back. */
const Exchange = ({ out, back }: { out: string; back: string }) => (
  <Box
    flexDirection="column"
    justifyContent="center"
    rowGap="s"
    paddingVertical={{ base: 'm', md: 'none' }}
    width={{ base: '100%', md: '9rem' }}
    flexShrink={0}
    textAlign="center"
  >
    <Text variant="caption" as="p">
      {out} <span className="inline-block rotate-90 md:rotate-0">→</span>
    </Text>
    <Text variant="caption" color="muted" as="p">
      <span className="inline-block rotate-90 md:rotate-0">←</span> {back}
    </Text>
  </Box>
)

/** Where a balance check happens: between the app and its own Redis, with Polar correcting the copy behind it. */
export const MeteringDiagram = () => (
  <Figure
    wide
    title="Balance checks never leave your infrastructure"
    subtitle="Polar stays the source of truth and corrects the local copy in the background"
    caption="Credits and settled totals only ever come from Polar. A local balance is never higher than Polar’s."
  >
    <Box flexDirection={{ base: 'column', md: 'row' }} width="100%">
      <Place
        name="Your app"
        holds={['track()', 'meter()', 'benefit()', 'Polar SDK']}
      />
      <Exchange out="Events" back="Balance" />
      <Place
        name="Your Redis"
        holds={[
          'Five-minute buckets',
          'Pending events',
          'Polar’s totals',
          'Delivery queue',
        ]}
      />
      <Exchange out="Batches" back="Totals, every 30 s" />
      <Place
        name="Polar"
        holds={['The same meters', 'The same buckets', 'Credits', 'Invoices']}
      />
    </Box>
  </Figure>
)
