import { Text } from '@polar-sh/orbit'
import { PlanGlyph } from '../home/PlanGlyph'
import type { Tier } from '../Pricing'
import { rate } from './fees'

const Plan = ({ tier, circles }: { tier: Tier; circles: number }) => (
  <li className="flex min-w-0 flex-col gap-8 rounded-lg bg-[#f4f4f4] p-6 text-left text-[#111112]">
    <div className="flex flex-col gap-1">
      <Text variant="heading-xxs" as="h2" color="inherit">
        {tier.name}
      </Text>
      <span className="text-[#6b6c6e]">
        <Text variant="body" as="p" color="inherit">
          {tier.desc}
        </Text>
      </span>
    </div>
    <div className="flex justify-center py-2">
      <PlanGlyph circles={circles} />
    </div>
    <div className="flex flex-col gap-1">
      <Text variant="heading-xxs" as="p" color="inherit">
        {tier.monthly ? `$${tier.monthly} a month` : 'Free'}
      </Text>
      <span className="text-[#6b6c6e]">
        <Text variant="body" as="p" color="inherit">
          {rate(tier)} per transaction
        </Text>
      </span>
    </div>
    <ul className="flex flex-col border-t border-[#e4e4e4]">
      {tier.features.map((feature) => (
        <li key={feature} className="border-b border-[#e4e4e4] py-3">
          <Text variant="body" as="span" color="inherit">
            {feature}
          </Text>
        </li>
      ))}
    </ul>
  </li>
)

/** The four plans side by side: what each is for, what it costs, and what it adds. */
export const PlanCards = ({ tiers }: { tiers: Tier[] }) => (
  <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
    {tiers.map((tier, index) => (
      <Plan key={tier.name} tier={tier} circles={index + 1} />
    ))}
  </ul>
)
