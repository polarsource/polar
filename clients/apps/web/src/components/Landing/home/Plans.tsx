import { Text } from '@polar-sh/orbit'
import { DisplayTitle } from '../DisplayTitle'
import type { Tier } from '../Pricing'
import { PageLink, PillLink, PROSE, SECTION_TITLE } from './ground'

const Plan = ({ tier }: { tier: Tier }) => (
  <li className="flex min-w-0">
    <PageLink
      href="/pricing"
      className="flex min-h-56 w-full flex-col justify-between gap-10 rounded-lg bg-[#f4f4f4] p-6 text-[#111112] transition-colors duration-200 hover:bg-[#ececec] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff] md:min-h-[22rem]"
    >
      <Text variant="heading-xxs" as="h3" color="inherit">
        {tier.name}
      </Text>
      <span className="flex flex-col gap-4">
        <span className="flex items-baseline gap-2">
          <DisplayTitle as="p" size="clamp(3.25rem, 5vw, 4.5rem)">
            ${tier.monthly}
          </DisplayTitle>
          <span className={`text-[#6b6c6e] ${PROSE}`}>
            <Text variant="body" as="span" color="inherit">
              a month
            </Text>
          </span>
        </span>
        <span className={`text-[#6b6c6e] ${PROSE}`}>
          <Text variant="body" as="span" color="inherit">
            {tier.percent.toFixed(2)}% + {tier.cents}¢ per transaction
          </Text>
        </span>
      </span>
    </PageLink>
  </li>
)

/** Every plan, down to its name and its price. */
export const Plans = ({ tiers }: { tiers: Tier[] }) => (
  <div className="flex flex-col gap-10 md:gap-14">
    <div className="flex flex-wrap items-center justify-between gap-6">
      <DisplayTitle as="h2" size={SECTION_TITLE}>
        Start free, upgrade as you grow
      </DisplayTitle>
      <PillLink href="/pricing" label="Compare plans" />
    </div>
    <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
      {tiers.map((tier) => (
        <Plan key={tier.name} tier={tier} />
      ))}
    </ul>
  </div>
)
