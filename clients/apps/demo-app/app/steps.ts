// Code shown in the side panel, one step per part of the demo. Lines ending in
// `// !` are emphasized, and the marker is stripped before highlighting.

export type Step = 'config' | 'balance' | 'builtin' | 'custom' | 'grant'

export type StepFile = { name: string; code: string }

export type StepDefinition = {
  id: Step
  label: string
  title: string
  description: string
  files: StepFile[]
}

export const STEPS: StepDefinition[] = [
  {
    id: 'config',
    label: 'Config',
    title: 'Pricing as code',
    description:
      'Events, meters, benefits and products live in one typed config. The SDK reads it, so every external ID below is type-checked.',
    files: [
      {
        name: 'polar.config.ts',
        code: `export default defineConfig({
  events: ({ event }) => ({
    tool_call: event(
      z.object({
        tool: z.string(),
        server: z.enum(['builtin', 'custom']),
        success: z.boolean(),
        duration_ms: z.int(),
      }),
    ),
  }),
  meters: ({ meter, events }) => ({
    tool_call: meter('Tool calls').on(events.tool_call).count(),
  }),
  benefits: ({ flag, credits }) => ({
    custom_servers: flag('Custom servers'),
    tool_calls: credits('Included tool calls')
      .meter('tool_call')
      .units(1000),
    free_tool_calls: credits('Free tool calls')
      .meter('tool_call')
      .units(5),
  }),
  products: ({ product, free, fixed, meter }) => ({
    free: product('Free')
      .prices(free())
      .recurring('monthly')
      .grants(['free_tool_calls']),
    pro: product('Pro')
      .prices(
        fixed().amount(usd(99.99), eur(99.99)),
        meter('tool_call')
          .flat()
          .amount(perThousand(usd(1)), perThousand(eur(0.9))),
      )
      .recurring('monthly')
      .grants(['custom_servers', 'tool_calls']),
  }),
})`,
      },
      {
        name: 'polar.ts',
        code: `import { createPolar } from '@polar-sh/sdk/2027-01'
import config from './polar.config'

export const polar = createPolar({ // !
  accessToken: process.env.POLAR_ACCESS_TOKEN,
  config, // !
})`,
      },
    ],
  },
  {
    id: 'balance',
    label: 'Balance',
    title: 'Read the credit balance',
    description:
      'The customer meter holds the balance. Its external ID comes from the config. Pristine means the balance includes every event this server tracked, which the demo works out itself.',
    files: [
      {
        name: 'polar.ts',
        code: `const { items } = await polar.customerMeters.list({ // !
  external_customer_id: userId,
  external_meter_id: 'tool_call', // !
  limit: 1,
})
const balance = items[0]?.balance ?? 0

// Compare the meter's last update with the last flush
const pristine = updatedAt(items[0]) >= lastTrackedAt.get(userId) // !`,
      },
    ],
  },
  {
    id: 'builtin',
    label: 'Built-in',
    title: 'Gate on balance, then track usage',
    description:
      'Check the meter balance before doing the work, then track one event per call. The config types the event name and its metadata.',
    files: [
      {
        name: 'polar.ts',
        code: `const { balance } = await getBalance(userId) // !
if (balance < count) { // !
  return { paywall: true }
}

// … run the tool …

const customer = polar.actor({ external_customer_id: userId }) // !
await customer.track({ // !
  name: 'tool_call',
  metadata: { tool: 'search', server: 'builtin', success: true, duration_ms: 420 }, // !
})
await polar.flush() // !`,
      },
    ],
  },
  {
    id: 'custom',
    label: 'Custom',
    title: 'Gate on a feature flag',
    description:
      'Custom servers are a flag benefit that only Pro grants. An active grant of it means this customer has it right now.',
    files: [
      {
        name: 'polar.ts',
        code: `const { items } = await polar.benefitGrants.list({ // !
  external_customer_id: userId,
  external_benefit_id: 'custom_servers', // !
  is_granted: true,
  limit: 1,
})
if (items.length === 0) { // !
  return { paywall: true }
}

// … run the tool on the customer's server, then track it …`,
      },
    ],
  },
  {
    id: 'grant',
    label: 'Grant',
    title: 'Grant credits without a purchase',
    description:
      'Reward an action with credits straight from your server by crediting the customer meter.',
    files: [
      {
        name: 'polar.ts',
        code: `await saveSurveyAnswer(userId, answer)

await polar.customerMeters.credits({ // !
  external_customer_id: userId,
  external_meter_id: 'tool_call', // !
  units: 10,
})`,
      },
    ],
  },
]
