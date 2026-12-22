import { Text } from '@polar-sh/orbit'
import type { Tier } from '../Pricing'
import { dollars, rate } from './fees'

const FEES = [
  ['International cards', '+1.5%', 'Cards issued outside the US.'],
  [
    'Payouts',
    '$2 a month + 0.25% + $0.25',
    'Charged by Stripe in months with a payout, and per payout. Polar adds no markup.',
  ],
  [
    'Currency conversion',
    '0.25% to 1%',
    '0.25% in the EU, up to 1% in other countries.',
  ],
  [
    'Disputes',
    '$15 each',
    'Charged by the card networks whatever the outcome, so it cannot be refunded.',
  ],
] as const

/** Everything charged beyond a plan's own rate. */
export const OtherFees = () => (
  <div className="flex flex-col gap-6">
    <dl className="flex flex-col border-t border-[#e4e4e4]">
      {FEES.map(([name, amount, note]) => (
        <div
          key={name}
          className="grid gap-x-6 gap-y-1 border-b border-[#e4e4e4] py-5 md:grid-cols-[1fr_1fr_1.5fr]"
        >
          <dt>
            <Text variant="body" as="span" color="inherit">
              {name}
            </Text>
          </dt>
          <dd className="tabular-nums">
            <Text variant="body" as="span" color="inherit">
              {amount}
            </Text>
          </dd>
          <dd className="text-[#6b6c6e]">
            <Text variant="body" as="span" color="inherit" wrap="pretty">
              {note}
            </Text>
          </dd>
        </div>
      ))}
    </dl>
    <span className="max-w-2xl text-[#6b6c6e]">
      <Text variant="body" as="p" color="inherit" wrap="pretty">
        We reserve the right to pass on any other fees Stripe might impose in
        the future. Sellers with high chargeback rates risk intervention or
        suspension, since Polar answers to the card networks as the Merchant of
        Record.
      </Text>
    </span>
  </div>
)

const PRICE = 30
const VAT = 0.25
const INTERNATIONAL = 0.015
const TOTAL = PRICE * (1 + VAT)

const Line = ({ name, amount }: { name: string; amount: string }) => (
  <div className="flex items-baseline justify-between gap-6 py-3">
    <Text variant="body" as="span" color="inherit">
      {name}
    </Text>
    <span className="tabular-nums">
      <Text variant="body" as="span" color="inherit">
        {amount}
      </Text>
    </span>
  </div>
)

/** One sale worked through: what the customer pays, and what each plan takes from it. */
export const Example = ({ tiers }: { tiers: Tier[] }) => (
  <div className="grid gap-3 lg:grid-cols-[1fr_2fr]">
    <div className="flex flex-col justify-between gap-10 rounded-lg bg-[#f4f4f4] p-6 md:p-8">
      <Text variant="body" as="h3" color="inherit" wrap="pretty">
        A $30 purchase from Sweden, paid with an international card
      </Text>
      <div className="flex flex-col divide-y divide-[#e4e4e4]">
        <Line name="Product price" amount={dollars(PRICE, 2)} />
        <Line name="VAT, 25%" amount={dollars(PRICE * VAT, 2)} />
        <Line name="Customer pays" amount={dollars(TOTAL, 2)} />
      </div>
    </div>
    <div className="overflow-x-auto rounded-lg bg-[#f4f4f4] p-6 md:p-8">
      <table className="w-full min-w-[32rem] text-left">
        <thead>
          <tr className="text-[#6b6c6e]">
            {['Plan', 'Transaction fee', 'International', 'Total fees'].map(
              (heading) => (
                <th key={heading} className="pb-3 font-normal">
                  <Text variant="body" as="span" color="inherit">
                    {heading}
                  </Text>
                </th>
              ),
            )}
          </tr>
        </thead>
        <tbody>
          {tiers.map((tier) => {
            const fee = (TOTAL * tier.percent) / 100 + tier.cents / 100
            const international = TOTAL * INTERNATIONAL
            return (
              <tr key={tier.name} className="border-t border-[#e4e4e4]">
                {[
                  `${tier.name}, ${rate(tier)}`,
                  dollars(fee, 2),
                  dollars(international, 2),
                  dollars(fee + international, 2),
                ].map((cell) => (
                  <td key={cell} className="py-3 pr-4 tabular-nums">
                    <Text variant="body" as="span" color="inherit">
                      {cell}
                    </Text>
                  </td>
                ))}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  </div>
)
