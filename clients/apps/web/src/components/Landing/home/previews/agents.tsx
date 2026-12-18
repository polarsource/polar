import { ShimmerText } from '@/components/Shared/ShimmerText'
import { Text } from '@polar-sh/orbit'
import { Check } from '@polar-sh/orbit/icons'
import type { ReactNode } from 'react'
import { twMerge } from 'tailwind-merge'
import { Control, Headline, Label, Row, State } from './Window'

export interface Session {
  prompt: string
  /** What the agent is doing, what that becomes once it is done, and the thing it does it with. */
  steps: [doing: string, done: string, tool: string][]
  result: ReactNode
}

export const SIGNUP: Session = {
  prompt: 'Sign up for Polar, then add a Pro plan to this app',
  steps: [
    ['Reading the instructions', 'Read the instructions', 'auth.md'],
    ['Opening an organization', 'Opened an organization', 'Acme'],
    ['Creating a product', 'Created a product', 'Pro, $49 a month'],
  ],
  result: (
    <div className="flex items-center justify-between gap-4">
      <Headline name="Your claim code" value="amber-river-lemon" />
      <Control tone="solid" className="h-8 max-md:hidden">
        Claim
      </Control>
    </div>
  ),
}

export const BUILD: Session = {
  prompt: 'Add a checkout for the Pro plan',
  steps: [
    ['Installing the SDK', 'Installed the SDK', '@polar-sh/sdk'],
    ['Writing the checkout', 'Wrote the checkout', '2 files'],
    ['Testing a payment', 'Tested a payment', 'Sandbox'],
  ],
  result: (
    <div className="flex flex-col">
      <Row
        name="app/checkout/route.ts"
        value={<span className="text-[#17633a]">+14</span>}
        className="border-t-0 pt-0"
      />
      <Row
        name="app/webhooks/polar/route.ts"
        value={<span className="text-[#17633a]">+22</span>}
        className="pb-0"
      />
    </div>
  ),
}

export const OPERATE: Session = {
  prompt: 'Refund the last order from Northwind',
  steps: [
    ['Finding the customer', 'Found the customer', 'customers_list'],
    ['Finding the order', 'Found the order', 'orders_list'],
    ['Refunding it in full', 'Refunded it in full', 'refunds_create'],
  ],
  result: (
    <div className="flex items-center justify-between gap-4">
      <Headline name="Northwind, Pro" value="$49.00" />
      <State color="blue">Refunded</State>
    </div>
  ),
}

export const BUY: Session = {
  prompt: 'Get me the Pro plan, and ask before you pay',
  steps: [
    ['Reading the order', 'Read the order', 'get_checkout_state'],
    ['Adding details', 'Added details', 'set_customer_details'],
    ['Adding the card', 'Added the card', 'focus_card_number'],
  ],
  result: (
    <div className="flex items-center justify-between gap-4">
      <Headline name="Pro, a month" value="$49.00" />
      <Control tone="solid" className="h-8">
        Confirm
      </Control>
    </div>
  ),
}

/** A conversation with an agent, drawn up to the stage it has reached. What is still to come keeps its place, so nothing jumps. */
export const SessionPreview = ({
  session: { prompt, steps, result },
  stage,
}: {
  session: Session
  stage: number
}) => (
  <div
    aria-hidden
    className="relative flex w-full max-w-lg flex-col gap-6 rounded-xl bg-[#fafafa] p-4 text-[#111112] md:p-6"
  >
    <div className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-[#111112] px-4 py-2.5 text-white">
      <Text variant="body" as="span" color="inherit" wrap="pretty">
        {prompt}
      </Text>
    </div>
    <div className="flex flex-col gap-3 px-1">
      {steps.map(([doing, done, tool], index) => {
        const finished = stage > index + 1
        return (
          <div
            key={done}
            className={twMerge(
              'flex items-center gap-3',
              stage <= index && 'invisible',
            )}
          >
            <span className="flex size-4 items-center justify-center text-[#6b6c6e]">
              {finished ? (
                <Check size={16} />
              ) : (
                <span className="size-3.5 animate-spin rounded-full border-[1.5px] border-[#dcdcdc] border-t-[#6b6c6e] motion-reduce:animate-none" />
              )}
            </span>
            <Label>
              {finished ? done : <ShimmerText>{doing}</ShimmerText>}
            </Label>
            <span className="ml-auto min-w-0 truncate">
              <Label muted>{tool}</Label>
            </span>
          </div>
        )
      })}
    </div>
    <div
      className={twMerge(
        'flex min-h-28 flex-col justify-center rounded-lg bg-white p-4 transition-[opacity,translate] duration-300 md:p-5',
        stage <= steps.length && 'invisible translate-y-2 opacity-0',
      )}
    >
      {result}
    </div>
  </div>
)
