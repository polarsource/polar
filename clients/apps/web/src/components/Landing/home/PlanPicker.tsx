'use client'

import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import { useId, useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { DisplayTitle } from '../DisplayTitle'
import type { Tier } from '../Pricing'
import { PageLink } from './ground'
import { Light } from './Light'
import { PlanGlyph } from './PlanGlyph'

/** Monthly sales the slider stops at, in dollars. */
const STOPS = [
  500, 1_000, 2_000, 3_000, 5_000, 7_500, 10_000, 15_000, 20_000, 30_000,
  40_000, 60_000, 80_000, 120_000, 160_000, 250_000, 500_000,
]
const ORDER = 50
const THUMB = 28

const dollars = (amount: number) =>
  `$${Math.round(amount).toLocaleString('en-US')}`

/** The plan and its transaction fees for a month of sales, in dollars. */
const costOf = ({ monthly, percent, cents }: Tier, sales: number) =>
  monthly + (sales * percent + (sales / ORDER) * cents) / 100

const SalesSlider = ({
  stop,
  onChange,
}: {
  stop: number
  onChange: (stop: number) => void
}) => {
  const id = useId()
  const share = stop / (STOPS.length - 1)
  const sales = `${dollars(STOPS[stop])} a month`

  return (
    <div className="flex w-full flex-col gap-4">
      <div className="flex items-baseline justify-between gap-6">
        <label htmlFor={id}>
          <Text variant="body" as="span" color="muted">
            You sell for
          </Text>
        </label>
        <span className="tabular-nums">
          <Text variant="heading-xxs" as="span" color="inherit">
            {sales}
          </Text>
        </span>
      </div>
      <div className="relative flex h-7 items-center">
        <div className="absolute inset-x-0 h-1.5 rounded-full bg-[#ececec]" />
        <div
          className="absolute left-0 h-1.5 rounded-full bg-[#111112]"
          style={{
            width: `calc(${share} * (100% - ${THUMB}px) + ${THUMB / 2}px)`,
          }}
        />
        <input
          id={id}
          type="range"
          min={0}
          max={STOPS.length - 1}
          value={stop}
          aria-valuetext={sales}
          onChange={(event) => onChange(Number(event.target.value))}
          className="relative h-7 w-full cursor-grab appearance-none rounded-full bg-transparent outline-offset-4 focus-visible:outline-2 focus-visible:outline-[#0a3cff] active:cursor-grabbing [&::-moz-range-thumb]:size-7 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-[#111112] [&::-webkit-slider-thumb]:size-7 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-[#111112]"
        />
      </div>
      <Text variant="default" as="p" color="muted">
        Plan and fees, at {dollars(ORDER)} an order on US cards.
      </Text>
    </div>
  )
}

const Plan = ({
  tier,
  circles,
  cost,
  best,
}: {
  tier: Tier
  circles: number
  cost: number
  best: boolean
}) => (
  <li className="flex min-w-0">
    <PageLink
      href="/resources/pricing"
      className={twMerge(
        'group relative flex min-h-52 w-full flex-col justify-between gap-6 rounded-lg bg-[#f4f4f4] p-6 text-[#111112] transition-colors duration-200 hover:bg-[#eeeeee] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff] motion-reduce:transition-none md:min-h-[24rem]',
        best && 'bg-[#191a30] text-white hover:bg-[#191a30]',
      )}
    >
      {best ? (
        <Light name="lowest-cost" sizes="(min-width: 1024px) 25vw, 100vw" />
      ) : null}
      <span className="relative flex items-baseline justify-between gap-4">
        <Text variant="heading-xxs" as="h3" color="inherit">
          {tier.name}
        </Text>
        {best ? (
          <Text variant="body" as="span" color="inherit">
            Lowest cost
          </Text>
        ) : null}
      </span>
      <span className="relative flex justify-center">
        <PlanGlyph circles={circles} />
      </span>
      <span className="relative flex items-end justify-between gap-6">
        <span className="flex flex-col gap-1">
          <span className="tabular-nums">
            <Text variant="heading-xxs" as="span" color="inherit">
              {dollars(cost)} a month
            </Text>
          </span>
          <span className={best ? 'text-white/75' : 'text-[#6b6c6e]'}>
            <Text variant="body" as="span" color="inherit">
              {tier.monthly ? `$${tier.monthly}` : 'Free'}, then{' '}
              {tier.percent.toFixed(2)}% + {tier.cents}¢
            </Text>
          </span>
        </span>
        <span className="pb-0.5 transition-[translate] group-hover:translate-x-1 motion-reduce:transition-none">
          <ArrowRight size={18} />
        </span>
      </span>
    </PageLink>
  </li>
)

/** A month of sales on a slider, and what it costs on every plan. The cheapest plan lights up. */
export const PlanPicker = ({ tiers }: { tiers: Tier[] }) => {
  const [stop, setStop] = useState(6)
  const costs = tiers.map((tier) => costOf(tier, STOPS[stop]))
  const best = costs.indexOf(Math.min(...costs))

  return (
    <div className="flex flex-col gap-12 md:gap-16">
      <div className="grid gap-x-3 gap-y-10 md:grid-cols-2 md:items-end">
        <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
          Start free, upgrade as you grow
        </DisplayTitle>
        <SalesSlider stop={stop} onChange={setStop} />
      </div>
      <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
        {tiers.map((tier, index) => (
          <Plan
            key={tier.name}
            tier={tier}
            circles={index + 1}
            cost={costs[index]}
            best={index === best}
          />
        ))}
      </ul>
    </div>
  )
}
