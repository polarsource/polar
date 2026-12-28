import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Figure } from './Figure'

const READS = [
  { percentile: 'p50', ms: 1.7 },
  { percentile: 'p95', ms: 14 },
  { percentile: 'p99', ms: 25 },
]

const SLOWEST = Math.max(...READS.map(({ ms }) => ms))

/** How long a balance read takes at three percentiles, as bars from zero on one linear scale. */
export const LatencyChart = () => (
  <Figure
    title="Balance read latency"
    subtitle="10,000 events per second, 1,000 customers"
  >
    <Box as="ul" flexDirection="column" rowGap="l">
      {READS.map(({ percentile, ms }) => (
        <Box as="li" key={percentile} display="flex" alignItems="center">
          <Box width="3rem" flexShrink={0}>
            <Text variant="body" color="muted" as="span">
              {percentile}
            </Text>
          </Box>
          <div className="dark:border-polar-700 flex flex-1 items-center border-l border-gray-200 py-1">
            <div
              className="h-1 shrink-0 bg-black dark:bg-white"
              style={{ width: `calc((100% - 5rem) * ${ms / SLOWEST})` }}
            />
            <Box paddingLeft="m">
              <Text variant="body" as="span" tabularNums wrap="nowrap">
                {ms} ms
              </Text>
            </Box>
          </div>
        </Box>
      ))}
    </Box>
  </Figure>
)
