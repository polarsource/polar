import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { PropsWithChildren } from 'react'
import { Figure } from './Figure'

const Card = ({ children }: PropsWithChildren) => (
  <div className="dark:border-polar-700 dark:bg-polar-950 rounded-lg border border-gray-200 bg-white p-4 md:p-6">
    {children}
  </div>
)

const LINE = 'border-gray-300 dark:border-polar-600'

const USES = ['Enforced on each request', 'Invoiced to your customer']

/** One meter in the config file, read in two places that count the same usage. */
export const SharedMeter = () => (
  <Figure title="The same meter in your app and on the invoice">
    <Box flexDirection="column">
      <Card>
        <Box flexDirection="column" rowGap="s">
          <Text variant="caption" color="muted" as="p">
            polar.config.ts
          </Text>
          <div>
            <Text variant="caption" monospace as="p">
              meter(&apos;Tokens&apos;)
            </Text>
            <Text variant="caption" monospace as="p">
              &nbsp;&nbsp;.on(events.completion)
            </Text>
            <Text variant="caption" monospace as="p">
              &nbsp;&nbsp;.sum(&apos;_llm.total_tokens&apos;)
            </Text>
          </div>
        </Box>
      </Card>
      <div aria-hidden>
        <div className={`mx-auto h-6 w-0 border-l ${LINE}`} />
        <div className="grid grid-cols-2 gap-4">
          <div className={`-mr-2 ml-[50%] h-6 border-t border-l ${LINE}`} />
          <div className={`mr-[50%] -ml-2 h-6 border-t border-r ${LINE}`} />
        </div>
      </div>
      <Grid templateColumns="repeat(2, minmax(0, 1fr))" gap="l">
        {USES.map((use) => (
          <Card key={use}>
            <Box flexDirection="column" rowGap="s">
              <Text variant="caption" color="muted" as="p">
                {use}
              </Text>
              <Text variant="body" as="p" tabularNums>
                1,200 tokens
              </Text>
            </Box>
          </Card>
        ))}
      </Grid>
    </Box>
  </Figure>
)
