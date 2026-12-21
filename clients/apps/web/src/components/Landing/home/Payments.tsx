import { Text } from '@polar-sh/orbit'
import { PillLink, TitledGround } from './ground'
import { Light } from './Light'
import { Points, type Point } from './Points'
import { CheckoutPreview } from './previews/selling'

const POINTS: Point[] = [
  {
    name: 'Local currency',
    body: 'Prices follow the customer’s country, with your default as the fallback.',
  },
  {
    name: 'Local methods',
    body: 'Cards, Apple Pay, Google Pay, iDEAL, UPI and more, chosen for each checkout.',
  },
  {
    name: 'Payment recovery',
    body: 'Failed renewals are retried four times over 21 days.',
  },
]

/** Getting paid: one checkout that fits itself to whoever opens it. */
export const Payments = () => (
  <TitledGround
    id="payments"
    title="Payments that feel local"
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          One checkout, hosted by us or embedded in your product.
        </Text>
        <PillLink
          href="/docs/features/checkout/payment-methods"
          label="Payment methods"
        />
      </>
    }
  >
    <div className="relative flex overflow-hidden rounded-lg pb-6 pl-6 md:pb-12 md:pl-12">
      <Light name="silver-payments" sizes="(min-width: 1024px) 75vw, 100vw" />
      <CheckoutPreview />
    </div>
    <Points points={POINTS} columns={3} />
  </TitledGround>
)
