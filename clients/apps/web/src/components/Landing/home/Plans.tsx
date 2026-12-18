import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import { DisplayTitle } from '../DisplayTitle'
import type { Tier } from '../Pricing'
import { PageLink } from './ground'
import { Light } from './Light'
import { PlanGlyph } from './PlanGlyph'

const Plan = ({ tier, circles }: { tier: Tier; circles: number }) => (
  <li className="flex min-w-0">
    <PageLink
      href="/resources/pricing"
      className="group relative flex min-h-52 w-full flex-col justify-between gap-6 rounded-lg bg-[#191a30] p-6 text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff] md:min-h-[24rem]"
    >
      <Light
        name={`plan-${tier.name.toLowerCase()}`}
        sizes="(min-width: 1024px) 25vw, (min-width: 768px) 50vw, 100vw"
      />
      <span className="relative">
        <Text variant="heading-xxs" as="h3" color="inherit">
          {tier.name}
        </Text>
      </span>
      <span className="relative flex justify-center">
        <PlanGlyph circles={circles} />
      </span>
      <span className="relative flex items-end justify-between gap-6">
        <span className="flex flex-col gap-1">
          <Text variant="heading-xxs" as="span" color="inherit">
            {tier.monthly ? `$${tier.monthly} a month` : 'Free'}
          </Text>
          <span className="text-white/75">
            <Text variant="body" as="span" color="inherit">
              <span className="whitespace-nowrap">
                {tier.percent.toFixed(2)}% + {tier.cents}¢
              </span>{' '}
              <span className="whitespace-nowrap">per transaction</span>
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

/** Every plan with what it costs a month and a transaction. */
export const Plans = ({ tiers }: { tiers: Tier[] }) => (
  <div className="flex flex-col gap-12 md:gap-16">
    <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
      Start free, upgrade as you grow
    </DisplayTitle>
    <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
      {tiers.map((tier, index) => (
        <Plan key={tier.name} tier={tier} circles={index + 1} />
      ))}
    </ul>
  </div>
)
