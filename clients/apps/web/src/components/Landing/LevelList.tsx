import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

const LEVELS = [
  ['L0', 'Manual. Invoices, spreadsheets and pricing set by gut.'],
  ['L1', 'Metered. Usage is billed, but nobody knows the margin on any of it.'],
  [
    'L2',
    'Aware. Margins are known in real time, for every customer, plan and model.',
  ],
  [
    'L3',
    'Predictive. Pricing changes are replayed against real history before they ship.',
  ],
  [
    'L4',
    'Supervised. Agents change pricing, credits and entitlements inside guardrails you set.',
  ],
  ['L5', 'Self-driving. The business adapts to its own costs and demand.'],
]

/** The levels of business autonomy, from manual to self-driving. */
export const LevelList = () => (
  <Box as="ul" flexDirection="column" rowGap="m">
    {LEVELS.map(([level, description]) => (
      <Box
        key={level}
        as="li"
        display="grid"
        gridTemplateColumns="3rem 1fr"
        color="text-primary"
      >
        <Text variant="heading-xs" as="p" color="inherit">
          {level}
        </Text>
        <Text variant="heading-xs" as="p" color="inherit" wrap="pretty">
          {description}
        </Text>
      </Box>
    ))}
  </Box>
)
