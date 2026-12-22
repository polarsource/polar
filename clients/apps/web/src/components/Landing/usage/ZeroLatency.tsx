import { LatencyChart } from '@/components/Blog/LatencyChart'
import { Button, Text } from '@polar-sh/orbit'
import Link from 'next/link'

const DOCS = '/docs/features/usage-based-billing/zero-latency-metering'
const POST = '/blog/zero-latency-metering'

/** With asChild the pill is a plain box around the link, so the link is stretched to fill it and carries the focus ring. */
const FILL =
  'outline-none after:absolute after:inset-0 after:rounded-full focus-visible:after:ring-2 focus-visible:after:ring-ring focus-visible:after:ring-offset-2 focus-visible:after:ring-offset-background'

const FACTS = [
  [
    'Inside your app',
    'Polar runs inside your app, and your Redis holds the state, so no new service needs to be deployed.',
  ],
  [
    'Corrected continuously',
    'Polar stays the source of truth and corrects the local copy, so it never drifts from the invoice.',
  ],
  [
    'Answers when Polar is down',
    'Balance checks keep working in your Redis. Events reach Polar once it is back.',
  ],
] as const

/** Balance checks answered from the customer's own Redis: what that means, and how fast it reads. */
export const ZeroLatency = () => (
  <div className="grid grid-cols-1 gap-12 lg:grid-cols-12 lg:gap-8">
    <div className="flex flex-col gap-12 lg:col-span-5 lg:justify-between">
      <div className="flex flex-col gap-8">
        <div className="flex flex-col gap-6">
          <Text variant="heading-m" as="h2" wrap="balance">
            Zero-latency metering
          </Text>
          <Text variant="heading-xxs" color="muted" wrap="pretty">
            Check a customer&apos;s usage, credits and balance without a network
            round trip to Polar.
          </Text>
        </div>
        <div className="flex items-center gap-3">
          <Button asChild>
            <Link href={POST} className={FILL}>
              Read the announcement
            </Link>
          </Button>
          <Button asChild variant="ghost">
            <a href={DOCS} className={FILL}>
              Documentation
            </a>
          </Button>
        </div>
      </div>
      <dl className="flex flex-col">
        {FACTS.map(([name, line]) => (
          <div
            key={name}
            className="dark:border-polar-800 flex flex-col gap-1 border-t border-gray-200 py-5 last:border-b"
          >
            <dt className="text-base">{name}</dt>
            <dd className="dark:text-polar-500 text-base text-gray-500">
              {line}
            </dd>
          </div>
        ))}
      </dl>
    </div>
    <div className="lg:col-span-6 lg:col-start-7 lg:self-center [&>figure]:my-0">
      <LatencyChart />
    </div>
  </div>
)
