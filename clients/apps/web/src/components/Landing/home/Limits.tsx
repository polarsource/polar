import { Text } from '@polar-sh/orbit'
import { PillLink, TitledGround } from './ground'
import { LimitsFigure } from './LimitsFigure'
import { Points, type Point } from './Points'

const POINTS: Point[] = [
  {
    name: 'Block',
    body: 'Stop the request when the balance is gone.',
  },
  {
    name: 'Downgrade',
    body: 'Fall back to a cheaper model instead of failing.',
  },
  {
    name: 'Top up',
    body: 'Grant more credits and the balance follows within 30 seconds.',
  },
  {
    name: 'Bill overage',
    body: 'With a metered price, usage beyond the credits lands on the next invoice.',
  },
]

/** Keeping spend in hand: the balance read before each call, and what to do when it runs out. */
export const Limits = () => (
  <TitledGround
    id="limits"
    title={
      <>
        Spend control{' '}
        <span className="block text-[#8a8b8d]">before the model runs</span>
      </>
    }
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          Read the balance before every call. What happens at zero is your
          decision, in your own code.
        </Text>
        <PillLink
          href="/docs/features/usage-based-billing/credits"
          label="How credits work"
        />
      </>
    }
  >
    <LimitsFigure />
    <Points points={POINTS} columns={4} />
  </TitledGround>
)
