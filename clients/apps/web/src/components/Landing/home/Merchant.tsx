import { Text } from '@polar-sh/orbit'
import { PillLink, TitledGround } from './ground'
import { Light } from './Light'
import { Points, type Point } from './Points'
import { TaxesPreview } from './previews/selling'

const POINTS: Point[] = [
  {
    name: 'Tax',
    body: 'VAT, GST and sales tax, charged at checkout, filed and paid.',
  },
  {
    name: 'Invoices',
    body: 'A tax-correct invoice for every order.',
  },
  {
    name: 'Disputes',
    body: 'Received by us, and settled with the card network.',
  },
  {
    name: 'Payouts',
    body: 'One balance, withdrawn when you choose.',
  },
]

/** What Polar takes over as the seller of record. */
export const Merchant = () => (
  <TitledGround
    id="merchant-of-record"
    title="Sell anywhere, leave the tax to us"
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          Polar is your merchant of record. We are the seller on paper, so the
          tax liability is ours.
        </Text>
        <PillLink
          href="/features/merchant-of-record"
          label="Merchant of record"
        />
      </>
    }
  >
    <div className="relative flex overflow-hidden rounded-lg pb-6 pl-6 md:pb-12 md:pl-12">
      <Light name="silver-merchant" sizes="(min-width: 1024px) 75vw, 100vw" />
      <TaxesPreview />
    </div>
    <Points points={POINTS} columns={4} />
  </TitledGround>
)
