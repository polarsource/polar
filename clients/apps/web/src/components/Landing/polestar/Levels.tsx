import { Text } from '@polar-sh/orbit'
import { Light } from '../home/Light'

const LEVELS = [
  ['L0', 'Manual', 'Invoices, spreadsheets and pricing set by gut.'],
  [
    'L1',
    'Metered',
    'Usage is billed, but nobody knows the margin on any of it.',
  ],
  [
    'L2',
    'Aware',
    'Margins are known in real time, for every customer, plan and model.',
  ],
  [
    'L3',
    'Predictive',
    'Pricing changes are replayed against real history before they ship.',
  ],
  [
    'L4',
    'Supervised',
    'Agents change pricing, credits and entitlements inside guardrails you set.',
  ],
  ['L5', 'Self-driving', 'The business adapts to its own costs and demand.'],
]

const LAST = LEVELS.length - 1

/** A ring, closed as far as the level has come. */
const Dial = ({ level }: { level: number }) => (
  <svg
    aria-hidden
    viewBox="0 0 120 120"
    fill="none"
    stroke="currentColor"
    strokeWidth={1}
    className="size-30 md:size-36"
  >
    <circle cx={60} cy={60} r={48} strokeOpacity={0.2} />
    {level > 0 ? (
      <circle
        cx={60}
        cy={60}
        r={48}
        pathLength={100}
        strokeDasharray={`${(level / LAST) * 100} 100`}
        transform="rotate(-90 60 60)"
      />
    ) : null}
  </svg>
)

/** The levels of business autonomy, from manual to self-driving, with the last one lit. */
export const Levels = () => (
  <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
    {LEVELS.map(([level, name, body], index) => (
      <li
        key={level}
        className={`relative flex min-h-72 flex-col justify-between gap-6 overflow-hidden rounded-lg p-6 md:min-h-[24rem] ${index === LAST ? 'bg-[#3b4a62] text-white' : 'bg-[#f4f4f4]'}`}
      >
        {index === LAST ? (
          <Light
            name="polestar"
            sizes="(min-width: 1024px) 25vw, (min-width: 640px) 50vw, 100vw"
          />
        ) : null}
        <span className="relative flex items-baseline justify-between gap-4">
          <Text variant="heading-xxs" as="h3" color="inherit">
            {name}
          </Text>
          <span className="opacity-60">
            <Text variant="heading-xxs" as="span" color="inherit">
              {level}
            </Text>
          </span>
        </span>
        <div className="relative flex justify-center">
          <Dial level={index} />
        </div>
        <div className="relative opacity-70 md:min-h-[4.5rem]">
          <Text variant="body" as="p" color="inherit" wrap="pretty">
            {body}
          </Text>
        </div>
      </li>
    ))}
  </ol>
)
