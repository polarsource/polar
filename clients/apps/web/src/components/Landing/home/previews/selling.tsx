import { Status } from '@polar-sh/orbit'
import { Control, Headline, Label, Row, Window } from './Window'

/** The hosted checkout as it opens in Amsterdam, for something bought once. iDEAL only takes one-time purchases. */
export const CheckoutPreview = () => (
  <Window>
    <div className="flex w-full flex-col md:flex-row">
      <div className="flex flex-1 flex-col gap-8 p-6 md:p-10">
        <div className="flex items-center gap-3">
          <span className="flex size-6 items-center justify-center rounded-full bg-[#111112] text-white">
            <Label>A</Label>
          </span>
          <Label>Acme</Label>
        </div>
        <Headline name="10,000 credits" value="€49.00" />
        <div className="flex flex-col">
          <Row name="Subtotal" value="€40.50" muted />
          <Row name="VAT, 21%" value="€8.50" muted />
          <Row name="Total" value="€49.00" />
        </div>
      </div>
      <div className="flex flex-1 flex-col gap-5 border-[#ececec] p-6 max-md:border-t md:border-l md:p-10">
        <div className="flex flex-col gap-2">
          <Label>Email</Label>
          <Control className="justify-start">sanne@example.com</Control>
        </div>
        <div className="flex flex-col gap-2">
          <Label>Payment method</Label>
          <div className="grid grid-cols-3 gap-2">
            <Control tone="selected" className="px-2">
              iDEAL
            </Control>
            <Control className="px-2">Card</Control>
            <Control className="px-2">Apple Pay</Control>
          </div>
        </div>
        <div className="flex flex-col gap-2">
          <Label>Billing address</Label>
          <Control className="justify-start">Netherlands</Control>
        </div>
        <Control tone="solid" className="mt-3">
          Pay now
        </Control>
      </div>
    </div>
  </Window>
)

const JURISDICTIONS = [
  { place: 'United Kingdom', code: 'GB', orders: 7, tax: '$138.60' },
  { place: 'Netherlands', code: 'NL', orders: 4, tax: '$100.80' },
  { place: 'California', code: 'United States', orders: 9, tax: '$94.50' },
  { place: 'Germany', code: 'DE', orders: 8, tax: '$44.08' },
]

const COLUMNS =
  'grid grid-cols-[1fr_auto] items-center gap-6 border-t border-[#ececec] py-3 md:grid-cols-[2fr_1fr_1fr_1fr]'

/** The Taxes page of the dashboard: what Polar has filed, and where. */
export const TaxesPreview = () => (
  <Window>
    <div className="flex w-full flex-col gap-8 p-6 md:p-10">
      <div className="grid gap-6 md:grid-cols-[2fr_3fr]">
        <Headline name="Tax remitted by Polar" value="$523.44" />
        <div className="max-md:hidden">
          <Headline name="Jurisdictions covered" value="9" />
        </div>
      </div>
      <div className="flex flex-col">
        <div className={COLUMNS}>
          <Label muted>Jurisdiction</Label>
          <span className="max-md:hidden">
            <Label muted>Orders</Label>
          </span>
          <span className="max-md:hidden">
            <Label muted>Status</Label>
          </span>
          <span className="text-right">
            <Label muted>Tax handled</Label>
          </span>
        </div>
        {JURISDICTIONS.map(({ place, code, orders, tax }) => (
          <div key={place} className={COLUMNS}>
            <span className="flex gap-2">
              <Label>{place}</Label>
              <Label muted>{code}</Label>
            </span>
            <span className="max-md:hidden">
              <Label>{orders}</Label>
            </span>
            <span className="max-md:hidden">
              <Status status="Handled" color="green" />
            </span>
            <span className="text-right">
              <Label>{tax}</Label>
            </span>
          </div>
        ))}
      </div>
    </div>
  </Window>
)
