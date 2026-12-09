'use client'

import { Grid, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useMemo } from 'react'
import { MarginChart } from '../chapters/MarginChart'
import { useTweenedValues } from '../chapters/useTweened'
import { dollars, percent, useUsageStream } from '../chapters/useUsageStream'
import { Sheet, Window } from './Frame'

/** Margin per customer this cycle. Acme matches the live chart; one customer runs below cost. */
const CUSTOMERS = [
  { name: 'Acme Inc', plan: 'Business', margin: 0.61 },
  { name: 'Northwind', plan: 'Business', margin: 0.62 },
  { name: 'Lumen', plan: 'Team', margin: 0.51 },
  { name: 'Atlas', plan: 'Flex', margin: -0.27 },
]

/** Fig. 04: Acme's revenue against inference cost as events stream in, and the margin of every customer. */
export const UnderstandFigure = () => {
  const { ref, totals, series, margin } = useUsageStream()
  const [cost, marginShown] = useTweenedValues(
    useMemo(() => [totals.cost, margin], [totals, margin]),
  )

  return (
    <Window flow={1} innerRef={ref} aside="Acme Inc">
      <Grid templateColumns={{ base: '1fr', lg: '3fr 2fr' }} gap="xs">
        <Sheet title="Unit economics">
          <Box justifyContent="between" alignItems="start" columnGap="l">
            <Box flexDirection="column" rowGap="xs">
              <Text fontSize={1} lineHeight="snug" color="text-secondary">
                Gross margin
              </Text>
              <Heading as="p" size="xs" fontVariantNumeric="tabular-nums">
                {percent(marginShown)}
              </Heading>
            </Box>
            <Box flexDirection="column" rowGap="xs" alignItems="end">
              <Text fontSize={1} lineHeight="snug" color="text-secondary">
                Inference cost
              </Text>
              <Heading as="p" size="xs" fontVariantNumeric="tabular-nums">
                {dollars(cost, 2)}
              </Heading>
            </Box>
          </Box>
          <Box flexDirection="column" height="18rem">
            <MarginChart series={series} />
          </Box>
        </Sheet>
        <Sheet title="Margin by customer">
          <Box flexDirection="column" rowGap="m">
            {CUSTOMERS.map((c) => (
              <Box
                key={c.name}
                justifyContent="between"
                alignItems="baseline"
                columnGap="l"
              >
                <Box alignItems="baseline" columnGap="s">
                  <Text>{c.name}</Text>
                  <Text color="text-secondary">{c.plan}</Text>
                </Box>
                <Box alignItems="center" columnGap="xs">
                  <Text
                    color={c.margin < 0 ? 'text-danger' : 'text-primary'}
                    fontVariantNumeric="tabular-nums"
                  >
                    {percent(c.margin)}
                  </Text>
                </Box>
              </Box>
            ))}
          </Box>
        </Sheet>
      </Grid>
    </Window>
  )
}
