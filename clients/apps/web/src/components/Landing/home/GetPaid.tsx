import { Text } from '@polar-sh/orbit'
import { PillLink, WideGround } from './ground'
import { LivingCheckout } from './LivingCheckout'

/** Money coming in from everywhere, and the tax that comes with it. */
export const GetPaid = () => (
  <WideGround
    id="payments"
    title={
      <>
        Sell everywhere{' '}
        <span className="block text-[#8a8b8d]">and leave the tax to us</span>
      </>
    }
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          One checkout, in the language, currency and payment method of whoever
          opens it. Polar is the seller on paper, so the tax is ours to file.
        </Text>
        <div className="flex flex-wrap gap-2">
          <PillLink
            href="/docs/features/checkout/payment-methods"
            label="Payment methods"
          />
          <PillLink
            href="/features/merchant-of-record"
            label="Merchant of record"
          />
        </div>
      </>
    }
  >
    <LivingCheckout />
  </WideGround>
)
