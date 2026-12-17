import { Status } from '@polar-sh/orbit'
import { ArrowUp } from '@polar-sh/orbit/icons'
import { twMerge } from 'tailwind-merge'
import { Headline, Label, Row, Window } from './Window'

const RANGES = ['24h', '7d', '30d', '90d']

/** Tokens on each of the last 30 days. They add up to the total above the chart. */
const DAYS = [
  35_300, 36_900, 36_200, 29_700, 28_900, 38_700, 39_900, 39_300, 41_500,
  40_700, 32_500, 31_700, 43_000, 44_600, 43_900, 46_600, 45_800, 36_500,
  35_800, 48_300, 50_300, 49_400, 52_100, 51_300, 41_200, 40_500, 54_900,
  56_800, 56_100, 55_900,
]
const CEILING = 60_000
const TICKS = ['60k', '40k', '20k', '0']

const USAGE = DAYS.map(
  (tokens, day) =>
    `${((day / (DAYS.length - 1)) * 100).toFixed(2)},${(100 - (tokens / CEILING) * 100).toFixed(2)}`,
).join(' ')

/** A meter’s usage over the last month. */
export const MeterPreview = () => (
  <Window>
    <div className="flex w-full flex-col gap-8 p-6">
      <div className="flex items-start justify-between gap-6">
        <Headline name="Tokens" value="1,284,300" />
        <div className="flex rounded-full bg-[#f0f0f0] p-0.5 max-sm:hidden">
          {RANGES.map((range) => (
            <span
              key={range}
              className={twMerge(
                'flex h-7 items-center rounded-full px-3',
                range === '30d' && 'bg-white shadow-xs',
              )}
            >
              <Label muted={range !== '30d'}>{range}</Label>
            </span>
          ))}
        </div>
      </div>
      <div className="flex min-h-36 grow flex-col gap-3">
        <div className="relative grow">
          <div className="absolute inset-0 flex flex-col justify-between">
            {TICKS.map((tick) => (
              <div key={tick} className="flex h-0 items-center gap-3">
                <span className="w-7 shrink-0">
                  <Label muted>{tick}</Label>
                </span>
                <span className="h-px grow bg-[#ececec]" />
              </div>
            ))}
          </div>
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="absolute inset-y-0 right-0 left-10 h-full w-[calc(100%-2.5rem)] overflow-visible"
          >
            <polyline
              points={USAGE}
              fill="none"
              stroke="#111112"
              strokeWidth={1.5}
              strokeLinejoin="round"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        </div>
        <div className="flex justify-between pl-10">
          <Label muted>18 Nov</Label>
          <Label muted>Today</Label>
        </div>
      </div>
    </div>
  </Window>
)

const CUSTOMERS = [
  { name: 'Acme', revenue: '$420', cost: '$160', margin: '62%' },
  { name: 'Northwind', revenue: '$380', cost: '$186', margin: '51%' },
  { name: 'Harbor', revenue: '$290', cost: '$84', margin: '71%' },
  { name: 'Lumen', revenue: '$120', cost: '$77', margin: '36%' },
]

const COLUMNS =
  'grid grid-cols-[2fr_1fr_1fr] gap-4 border-t border-[#ececec] py-3 sm:grid-cols-[2fr_1fr_1fr_1fr]'

/** What each customer brings in, costs and leaves. */
export const MarginPreview = () => (
  <Window>
    <div className="flex w-full flex-col gap-6 p-6">
      <Headline name="Gross margin" value="58%" />
      <div className="flex flex-col">
        <div className={COLUMNS}>
          <Label muted>Customer</Label>
          <span className="text-right max-sm:hidden">
            <Label muted>Revenue</Label>
          </span>
          <span className="text-right">
            <Label muted>Cost</Label>
          </span>
          <span className="text-right">
            <Label muted>Margin</Label>
          </span>
        </div>
        {CUSTOMERS.map(({ name, revenue, cost, margin }) => (
          <div key={name} className={COLUMNS}>
            <Label>{name}</Label>
            <span className="text-right max-sm:hidden">
              <Label>{revenue}</Label>
            </span>
            <span className="text-right">
              <Label>{cost}</Label>
            </span>
            <span className="text-right">
              <Label>{margin}</Label>
            </span>
          </div>
        ))}
      </div>
    </div>
  </Window>
)

/** A setting drawn as a slider, with the handle at a share of its width. */
const Slider = ({ at }: { at: number }) => (
  <div className="relative h-1.5 shrink-0 rounded-full bg-[#e2e3e3]">
    <div
      className="h-full rounded-full bg-[#111112]"
      style={{ width: `${at}%` }}
    />
    <span
      className="absolute top-1/2 size-5 -translate-1/2 rounded-full border border-[#d9dada] bg-white shadow-xs"
      style={{ left: `${at}%` }}
    />
  </div>
)

const Change = ({ from, to }: { from: string; to: string }) => (
  <span className="flex items-center gap-3">
    <Label muted>{from}</Label>
    <span className="flex items-center gap-1">
      <span className="text-emerald-600">
        <ArrowUp size={14} />
      </span>
      {to}
    </span>
  </span>
)

/** A price being tried on last month’s usage. */
export const SimulationPreview = () => (
  <Window>
    <div className="flex w-full flex-col gap-6 p-6">
      <Headline name="Pro, a month" value="$30" />
      <div className="py-2">
        <Slider at={60} />
      </div>
      <div className="flex flex-col">
        <Row name="Revenue" value={<Change from="$8,400" to="$12,600" />} />
        <Row name="Margin" value={<Change from="58%" to="72%" />} />
        <Row name="Replayed" value="1 to 30 November" muted />
      </div>
    </div>
  </Window>
)

/** The lowest margin allowed, and what happens to a customer below it. */
export const GuardrailPreview = () => (
  <Window>
    <div className="flex w-full flex-col gap-6 p-6">
      <Headline name="Minimum margin" value="40%" />
      <div className="py-2">
        <Slider at={40} />
      </div>
      <div className="flex flex-col">
        <Row
          name="Acme, 62%"
          value={<Status status="Within" color="green" />}
          className="py-2.5"
        />
        <Row
          name="Northwind, 51%"
          value={<Status status="Within" color="green" />}
          className="py-2.5"
        />
        <Row
          name="Lumen, 36%"
          value={<Status status="Cheaper model" color="yellow" />}
          className="py-2.5"
        />
      </div>
    </div>
  </Window>
)
