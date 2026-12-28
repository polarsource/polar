import { Text } from '@polar-sh/orbit'
import { DisplayTitle } from '../DisplayTitle'
import { PillLink, PROSE, WideGround } from './ground'

/** The widest read time the figure shows, in milliseconds. */
const SPAN = 30
const MARKS = [
  { at: 1.7, name: 'p50' },
  { at: 14, name: 'p95' },
  { at: 25, name: 'p99' },
]

/** How read times fall: most of them at once, and a long thin tail. The shape is drawn, not measured. */
const BARS = Array.from({ length: 120 }, (_, index) => {
  const ms = ((index + 0.5) / 120) * SPAN
  const spread = Math.log(ms / 1.7) / 1.28
  const density = Math.exp(-0.5 * spread * spread) / ms
  return Math.round(Math.min(1, density / 1.3) * 1000) / 1000
})

const Latency = () => (
  <div className="flex flex-col gap-10 rounded-lg bg-[#f4f4f4] p-6 md:gap-16 md:p-12">
    <div className="flex flex-col gap-3">
      <DisplayTitle as="p" size="clamp(2.75rem, 4.4vw, 4rem)">
        1.7 ms
      </DisplayTitle>
      <span className={`text-[#6b6c6e] ${PROSE}`}>
        <Text variant="body" as="span" color="inherit">
          Balance read, at 10,000 events a second
        </Text>
      </span>
    </div>
    <div aria-hidden className="flex flex-col gap-3">
      <div className="relative h-32 md:h-48">
        <svg
          viewBox="0 0 600 100"
          preserveAspectRatio="none"
          className="absolute inset-0 size-full"
        >
          {BARS.map((share, index) => (
            <rect
              key={index}
              x={index * 5 + 2}
              y={100 - Math.max(1, share * 100)}
              width={1}
              height={Math.max(1, share * 100)}
              fill="#111112"
            />
          ))}
        </svg>
        {MARKS.map(({ at }) => (
          <span
            key={at}
            className="absolute inset-y-0 border-l border-dotted border-[#111112]/30"
            style={{ left: `${(at / SPAN) * 100}%` }}
          />
        ))}
      </div>
      <div className="relative h-10 tabular-nums">
        {MARKS.map(({ at, name }) => (
          <span
            key={at}
            className="absolute flex flex-col whitespace-nowrap"
            style={{ left: `${(at / SPAN) * 100}%` }}
          >
            <Text variant="default" as="span" color="inherit">
              {at} ms
            </Text>
            <span className="text-[#6b6c6e]">
              <Text variant="default" as="span" color="inherit">
                {name}
              </Text>
            </span>
          </span>
        ))}
      </div>
    </div>
  </div>
)

/** The metering engine, and how fast it answers. */
export const Metering = () => (
  <WideGround
    id="metering"
    title={
      <>
        The world’s fastest{' '}
        <span className="block text-[#8a8b8d]">metering engine</span>
      </>
    }
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          Check usage, credits and balance before every model call, without a
          round trip to Polar.
        </Text>
        <PillLink href="/blog/zero-latency-metering" label="How it works" />
      </>
    }
  >
    <Latency />
  </WideGround>
)
