'use client'

import { Text } from '@polar-sh/orbit'
import { useState } from 'react'
import type { Tier } from '../Pricing'
import { AVERAGE_ORDER, cheapest, dollars, monthlyCost } from './fees'

const VOLUMES = [1000, 5000, 10000, 25000, 50000, 100000]

const short = (amount: number) => `$${amount / 1000}k`

const Row = ({
  tier,
  sales,
  most,
  best,
}: {
  tier: Tier
  sales: number
  most: number
  best: boolean
}) => {
  const cost = monthlyCost(tier, sales)
  return (
    <li
      className={`grid grid-cols-[5rem_1fr_auto] items-center gap-x-4 gap-y-1 border-b border-[#e4e4e4] py-4 md:grid-cols-[7rem_1fr_7rem_5rem] ${best ? 'text-[#111112]' : 'text-[#8a8b8d]'}`}
    >
      <Text variant="body" as="span" color="inherit">
        {tier.name}
      </Text>
      <span className="h-1.5 overflow-hidden rounded-full bg-[#e4e4e4]">
        <span
          className={`block h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none ${best ? 'bg-[#111112]' : 'bg-[#b9b9b9]'}`}
          style={{ width: `${(cost / most) * 100}%` }}
        />
      </span>
      <span className="text-right tabular-nums">
        <Text variant="body" as="span" color="inherit">
          {dollars(cost)}
        </Text>
      </span>
      <span className="col-start-3 text-right tabular-nums md:col-start-4">
        <Text variant="body" as="span" color="inherit">
          {((cost / sales) * 100).toFixed(1)}%
        </Text>
      </span>
    </li>
  )
}

/** What each plan costs a month at a chosen level of sales, with the cheapest one in ink. */
export const Calculator = ({ tiers }: { tiers: Tier[] }) => {
  const [sales, setSales] = useState(10000)
  const best = cheapest(tiers, sales)
  const most = Math.max(...tiers.map((tier) => monthlyCost(tier, sales)))

  return (
    <div className="flex flex-col gap-10 rounded-lg bg-[#f4f4f4] p-6 text-[#111112] md:p-10">
      <div className="flex flex-col gap-4">
        <Text variant="body" as="h3" color="inherit">
          Monthly sales
        </Text>
        <div
          role="radiogroup"
          aria-label="Monthly sales"
          className="flex flex-wrap gap-2"
        >
          {VOLUMES.map((volume) => (
            <button
              key={volume}
              type="button"
              role="radio"
              aria-checked={volume === sales}
              onClick={() => setSales(volume)}
              className={`cursor-pointer rounded-full px-4 py-2 tabular-nums outline-offset-2 transition-colors focus-visible:outline-2 focus-visible:outline-[#0a3cff] ${volume === sales ? 'bg-[#111112] text-white' : 'bg-white text-[#111112] hover:bg-[#ebebeb]'}`}
            >
              <Text variant="body" as="span" color="inherit">
                {short(volume)}
              </Text>
            </button>
          ))}
        </div>
      </div>
      <div className="flex flex-col gap-6">
        <div aria-live="polite">
          <Text variant="heading-xs" as="p" color="inherit">
            {best.name} costs least, at {dollars(monthlyCost(best, sales))} a
            month.
          </Text>
        </div>
        <div className="-mb-3 hidden grid-cols-[7rem_1fr_7rem_5rem] gap-x-4 text-right text-[#6b6c6e] md:grid">
          <span className="col-start-3">
            <Text variant="body" as="span" color="inherit">
              A month
            </Text>
          </span>
          <Text variant="body" as="span" color="inherit">
            Of sales
          </Text>
        </div>
        <ul className="flex flex-col border-t border-[#e4e4e4]">
          {tiers.map((tier) => (
            <Row
              key={tier.name}
              tier={tier}
              sales={sales}
              most={most}
              best={tier.name === best.name}
            />
          ))}
        </ul>
        <span className="text-[#6b6c6e]">
          <Text variant="body" as="p" color="inherit">
            Monthly fee and transaction fees at a ${AVERAGE_ORDER} average
            order. International card, payout and dispute fees come on top.
          </Text>
        </span>
      </div>
    </div>
  )
}
