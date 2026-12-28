import { Text } from '@polar-sh/orbit'
import { DisplayTitle } from '../DisplayTitle'
import { Ground, PillLink, PROSE } from './ground'

/** What the customer paid, in lines of one percent each, and how many of them went to costs. */
const LINES = 100
const COST = 32

const Figure = ({ amount, label }: { amount: string; label: string }) => (
  <span className="flex flex-col">
    <Text variant="heading-xxs" as="span" color="inherit">
      {amount}
    </Text>
    <span className={`text-[#6b6c6e] ${PROSE}`}>
      <Text variant="body" as="span" color="inherit">
        {label}
      </Text>
    </span>
  </span>
)

/** One customer's month: everything they paid as a row of lines, the first of them spent on serving them. */
const Month = () => (
  <div className="flex flex-col gap-5">
    <div aria-hidden className="flex h-40 justify-between md:h-64">
      {Array.from({ length: LINES }, (_, index) => (
        <span
          key={index}
          className={`w-px ${index < COST ? 'bg-[#dedede]' : 'bg-[#111112]'} ${index % 2 ? 'max-md:hidden' : ''}`}
        />
      ))}
    </div>
    <div
      className="grid tabular-nums"
      style={{ gridTemplateColumns: `${COST}fr ${LINES - COST}fr` }}
    >
      <Figure amount="$122.76" label="Cost" />
      <span className="flex justify-between gap-6">
        <Figure amount="$260.87" label="Kept, 68%" />
        <span className="text-right">
          <Figure amount="$383.63" label="Paid by Acme" />
        </span>
      </span>
    </div>
  </div>
)

/** The point of tracking both sides: what is left of what a customer pays. */
export const Worth = () => (
  <Ground
    id="margins"
    className="flex flex-col gap-14 pt-4 md:gap-24 md:pt-12 md:pb-48"
  >
    <div className="flex flex-col items-center gap-6 text-center">
      <DisplayTitle as="h2" size="clamp(1.625rem, 3.4vw, 2.75rem)">
        Know what every customer is worth
      </DisplayTitle>
      <div className={`max-w-md ${PROSE}`}>
        <Text variant="body" as="p" color="inherit" wrap="balance">
          Add a cost to the events you already send. Polar sets it against what
          the customer paid.
        </Text>
      </div>
      <PillLink href="/features/cost-insights" label="Cost insights" />
    </div>
    <Month />
  </Ground>
)
