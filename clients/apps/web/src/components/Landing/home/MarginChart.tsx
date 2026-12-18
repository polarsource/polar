import { Text } from '@polar-sh/orbit'
import type { PropsWithChildren } from 'react'
import { twMerge } from 'tailwind-merge'

/** Where today sits, in percent of the width. Everything after it is the future. */
const TODAY = 62
/** Days between two points on a line. */
const DAY = 2

type Curve = (x: number) => number

/** The same unevenness every time, so the server and the browser draw one chart. */
const uneven = (day: number) => {
  const value = Math.sin(day * 12.9898) * 43758.5453
  return value - Math.floor(value) - 0.5
}
/** Quieter at the weekend. */
const weekend = (day: number) => (day % 7 >= 5 ? 1 : 0)
const daily = (x: number, seed: number) => {
  const day = Math.round(x / DAY)
  return uneven(day + seed) + weekend(day) * 0.9
}

/** Heights in percent from the top. The prices part at today, so every curve meets there. */
const cost: Curve = (x) => 86 - x * 0.2 + daily(x, 40) * 1.6
const revenue: Curve = (x) => 66 - x * 0.36 + daily(x, 0) * 3
const nextRevenue: Curve = (x) =>
  revenue(x) - 20 * (1 - Math.exp(-Math.max(x - TODAY, 0) / 14))

const sample = (curve: Curve, from: number, to: number) =>
  Array.from({ length: (to - from) / DAY + 1 }, (_, index) => {
    const x = from + index * DAY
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

const GRID = [0, 1, 2, 3, 4]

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
    strokeLinejoin="round"
    strokeDasharray={dotted ? '3 4' : undefined}
  >
    {paths.map((path) => (
      <path key={path} d={path} vectorEffect="non-scaling-stroke" />
    ))}
  </svg>
)

const Kept = ({ shape }: { shape: string }) => (
  <div
    className="absolute inset-0 bg-[#111112]/[0.07]"
    style={{ clipPath: shape }}
  />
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
  <div aria-hidden className="relative mx-6 min-h-0 grow md:mx-8">
    <div className="absolute inset-0 flex flex-col justify-between">
      {GRID.map((row) => (
        <div key={row} className="h-px bg-[#111112]/[0.06]" />
      ))}
    </div>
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
      className="-translate-y-1/2"
    >
      $260 kept
    </Figure>
    <Figure
      step={2}
      x={100}
      y={nextRevenue(100)}
      className="-translate-y-full pb-6"
    >
      {live ? 'Pro at $30, live' : 'Pro at $30?'}
    </Figure>
  </div>
)
