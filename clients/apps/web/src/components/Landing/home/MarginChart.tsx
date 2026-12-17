import { Text } from '@polar-sh/orbit'
import type { PropsWithChildren } from 'react'
import { twMerge } from 'tailwind-merge'
import { Light } from './Light'

/** Where today sits, in percent of the width. Everything after it is the future. */
const TODAY = 62
const SAMPLES = 120

type Curve = (x: number) => number

const wobble: Curve = (x) =>
  Math.sin(x * 0.31) * 1.1 +
  Math.sin(x * 0.77 + 1) * 0.7 +
  Math.sin(x * 1.63 + 2) * 0.35

/** Heights in percent from the top. The prices part at today, so every curve meets there. */
const cost: Curve = (x) => 84 - x * 0.2 + wobble(x + 40) * 0.9
const revenue: Curve = (x) => 64 - x * 0.36 + wobble(x)
const nextRevenue: Curve = (x) =>
  revenue(x) - 20 * (1 - Math.exp(-Math.max(x - TODAY, 0) / 14))

const sample = (curve: Curve, from: number, to: number) =>
  Array.from({ length: SAMPLES + 1 }, (_, index) => {
    const x = from + ((to - from) * index) / SAMPLES
    return [x.toFixed(2), curve(x).toFixed(2)] as const
  })

const line = (curve: Curve, from: number, to: number) =>
  `M${sample(curve, from, to)
    .map((point) => point.join(' '))
    .join('L')}`

const between = (upper: Curve, lower: Curve, from: number, to: number) =>
  `polygon(${[...sample(upper, from, to), ...sample(lower, from, to).reverse()]
    .map(([x, y]) => `${x}% ${y}%`)
    .join(',')})`

const PAST = {
  cost: line(cost, 0, TODAY),
  revenue: line(revenue, 0, TODAY),
  kept: between(revenue, cost, 0, TODAY),
}
const FUTURE = {
  cost: line(cost, TODAY, 100),
  revenue: line(revenue, TODAY, 100),
  nextRevenue: line(nextRevenue, TODAY, 100),
  kept: between(nextRevenue, cost, TODAY, 100),
}

/** Uncovers what it holds from left to right, between two points of the width, as a step is scrolled. */
const Reveal = ({
  step,
  from,
  to,
  children,
}: PropsWithChildren<{ step: number; from: number; to: number }>) => (
  <div
    className="absolute inset-0"
    style={{
      opacity: `calc(var(--step-${step}, 0) * 50)`,
      clipPath: `inset(0 calc(${100 - from}% - var(--step-${step}, 0) * ${to - from}%) 0 0)`,
    }}
  >
    {children}
  </div>
)

const Lines = ({
  paths,
  dotted = false,
}: {
  paths: string[]
  dotted?: boolean
}) => (
  <svg
    viewBox="0 0 100 100"
    preserveAspectRatio="none"
    className="absolute inset-0 h-full w-full"
    fill="none"
    stroke="#111112"
    strokeWidth={1.5}
    strokeLinecap="round"
    strokeDasharray={dotted ? '0.1 5' : undefined}
  >
    {paths.map((path) => (
      <path key={path} d={path} vectorEffect="non-scaling-stroke" />
    ))}
  </svg>
)

const Kept = ({ shape }: { shape: string }) => (
  <div className="absolute inset-0" style={{ clipPath: shape }}>
    <Light name="payments" sizes="100vw" />
  </div>
)

/** A figure beside a curve, shown once its step is nearly drawn. */
const Figure = ({
  step,
  x,
  y,
  className,
  children,
}: PropsWithChildren<{
  step: number
  x: number
  y: number
  className?: string
}>) => (
  <div
    className={twMerge(
      'absolute pr-3 whitespace-nowrap tabular-nums md:pr-4',
      className,
    )}
    style={{
      right: `${100 - x}%`,
      top: `${y}%`,
      opacity: `calc(var(--step-${step}, 0) * 6 - 5)`,
    }}
  >
    <Text variant="body" as="span" color="inherit">
      {children}
    </Text>
  </div>
)

/** One customer's margin, drawn a step at a time: the cost, what is kept above it, a new price, and that price live. */
export const MarginChart = ({ live }: { live: boolean }) => (
  <div aria-hidden className="relative min-h-0 grow">
    <Reveal step={1} from={0} to={TODAY}>
      <Kept shape={PAST.kept} />
      <Lines paths={[PAST.revenue]} />
    </Reveal>
    <Reveal step={0} from={0} to={TODAY}>
      <Lines paths={[PAST.cost]} />
    </Reveal>
    <Reveal step={2} from={TODAY} to={100}>
      <Lines dotted paths={[FUTURE.cost, FUTURE.revenue, FUTURE.nextRevenue]} />
    </Reveal>
    <Reveal step={3} from={TODAY} to={100}>
      <Kept shape={FUTURE.kept} />
      <Lines paths={[FUTURE.cost, FUTURE.nextRevenue]} />
    </Reveal>

    <div
      className="absolute inset-y-0 w-px bg-[#111112]/15"
      style={{
        left: `calc(var(--step-0, 0) * ${TODAY}% + var(--step-3, 0) * ${100 - TODAY}%)`,
      }}
    />

    <Figure step={0} x={TODAY} y={cost(TODAY)} className="pt-10 md:pt-3">
      $160 cost
    </Figure>
    <Figure
      step={1}
      x={TODAY}
      y={revenue(TODAY)}
      className="-translate-y-full pb-3"
    >
      $420 earned
    </Figure>
    <Figure
      step={1}
      x={TODAY}
      y={(revenue(TODAY) + cost(TODAY)) / 2}
      className="-translate-y-1/2 text-white"
    >
      $260 kept
    </Figure>
    <Figure
      step={2}
      x={100}
      y={nextRevenue(96)}
      className="-translate-y-full pr-6 pb-4 md:pr-8"
    >
      {live ? 'Pro at $30, live' : 'Pro at $30?'}
    </Figure>
  </div>
)
