import { CheckOutlined } from '@polar-sh/orbit/icons'
import {
  EARLY_MEMBER_SUBSCRIPTION_SURCHARGE_BPS,
  isEarlyMemberPlan,
} from '@/utils/planSavings'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Pill } from '@polar-sh/orbit'
import { twMerge } from 'tailwind-merge'

const formatPrice = formatCurrency('standard', 'en-US')

const formatFee = (fee: schemas['OrganizationPlanFee']) =>
  `${(fee.percent / 100).toFixed(2)}% + $${(fee.fixed / 100).toFixed(2)}`

export const PlanCard = ({
  plan,
  isCurrent,
  isCurrentTier,
  isLocked,
  isSelected,
  onSelect,
  startupProgramOffer,
  annualMonthsFree,
}: {
  plan: schemas['OrganizationPlan']
  isCurrent: boolean
  /** The org is on this plan's tier at another billing interval. */
  isCurrentTier: boolean
  isLocked: boolean
  isSelected: boolean
  onSelect: () => void
  /** When set, this plan is the org's Startup Program target — render the
   * free-for-N-months highlight on top of the normal plan card. */
  startupProgramOffer?: { monthsFree: number }
  annualMonthsFree?: number | null
}) => {
  const amount = plan.price?.amount ?? 0
  const currency = plan.price?.currency ?? 'usd'
  const disabled = isCurrent || isLocked
  const showCurrent = isCurrent || isCurrentTier
  const hasOffer = startupProgramOffer != null && !isCurrent
  const offerMonths = startupProgramOffer?.monthsFree ?? 0
  return (
    <button
      type="button"
      onClick={onSelect}
      disabled={disabled}
      className={twMerge(
        'dark:border-polar-700 row-span-3 grid h-full w-full grid-rows-subgrid gap-y-8 rounded-2xl border bg-white p-8 text-left transition-colors dark:bg-transparent',
        disabled
          ? 'dark:bg-polar-800 cursor-not-allowed border-gray-200 bg-gray-50 opacity-70'
          : isSelected
            ? 'border-blue-500 bg-blue-50/40 dark:border-blue-500 dark:bg-blue-950/20'
            : 'dark:hover:border-polar-600 cursor-pointer hover:border-gray-300',
      )}
    >
      <Box flexDirection="column" rowGap="s">
        <Box alignItems="center" columnGap="m">
          <Heading level={3} size="xs">
            {plan.name}
          </Heading>
          {showCurrent && <Pill color="gray">Current</Pill>}
          {hasOffer && <Pill color="green">Free for {offerMonths} months</Pill>}
          {plan.highlight && !showCurrent && !hasOffer && (
            <Pill color="blue">Popular</Pill>
          )}
          {annualMonthsFree != null && !hasOffer && (
            <Pill color="green">
              {annualMonthsFree} {annualMonthsFree === 1 ? 'month' : 'months'}{' '}
              free
            </Pill>
          )}
        </Box>
        {plan.description && (
          <Text color="text-secondary">{plan.description}</Text>
        )}
      </Box>

      <Box flexDirection="column" rowGap="s">
        <Box alignItems="baseline" columnGap="xs">
          {hasOffer ? (
            <>
              <Heading as="span" size="s">
                Free
              </Heading>
              {amount > 0 && plan.recurring_interval && (
                <Text
                  color="text-secondary"
                  as="span"
                  textDecoration="line-through"
                >
                  {formatPrice(amount, currency)} / {plan.recurring_interval}
                </Text>
              )}
            </>
          ) : (
            <>
              <Heading as="span" size="s">
                {amount === 0 ? 'Free' : formatPrice(amount, currency)}
              </Heading>
              {amount > 0 && plan.recurring_interval && (
                <Text color="text-secondary" as="span">
                  / {plan.recurring_interval}
                </Text>
              )}
            </>
          )}
        </Box>
        {hasOffer && amount > 0 && plan.recurring_interval && (
          <Text color="text-secondary">
            Then {formatPrice(amount, currency)} / {plan.recurring_interval}{' '}
            after {offerMonths} months
          </Text>
        )}
        {plan.transaction_fee && (
          <Text color="text-secondary">
            {formatFee(plan.transaction_fee)} per transaction
            {isEarlyMemberPlan(plan) &&
              ` + ${(EARLY_MEMBER_SUBSCRIPTION_SURCHARGE_BPS / 100).toFixed(2)}% on subscription payments`}
          </Text>
        )}
      </Box>

      {(plan.features?.length ?? 0) > 0 && (
        <Box
          as="ul"
          flexDirection="column"
          rowGap="s"
          borderTopWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
          paddingTop="2xl"
        >
          {plan.features?.map((feature) => (
            <Box
              as="li"
              key={feature}
              display="flex"
              alignItems="start"
              columnGap="s"
            >
              <CheckOutlined
                className="mt-0.5 text-blue-500"
                fontSize="inherit"
              />
              <Text as="span">{feature}</Text>
            </Box>
          ))}
        </Box>
      )}
    </button>
  )
}
