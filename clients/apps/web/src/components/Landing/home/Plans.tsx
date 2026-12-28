import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import { DisplayTitle } from '../DisplayTitle'
import type { Tier } from '../Pricing'
import { PageLink, PROSE, SECTION_TITLE } from './ground'
import { PlanGlyph } from './PlanGlyph'

const Plan = ({ tier, circles }: { tier: Tier; circles: number }) => (
  <li className="flex min-w-0">
    <PageLink
      href="/pricing"
      className="group relative flex min-h-52 w-full flex-col justify-between gap-6 rounded-lg bg-[#f4f4f4] p-6 text-[#111112] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff] md:min-h-[24rem]"
    >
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
          <span className={`text-[#111112]/65 ${PROSE}`}>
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
    <DisplayTitle as="h2" size={SECTION_TITLE}>
      Start free, upgrade as you grow
    </DisplayTitle>
    <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
      {tiers.map((tier, index) => (
        <Plan key={tier.name} tier={tier} circles={index + 1} />
      ))}
    </ul>
  </div>
)
