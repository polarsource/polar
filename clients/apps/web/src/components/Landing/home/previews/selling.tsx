import { Apple, Banknote, ChevronDown, CreditCard } from '@polar-sh/orbit/icons'
import { twMerge } from 'tailwind-merge'
import { Control, Headline, Label, Row, State, Window } from './Window'

const METHODS = [
  { method: 'iDEAL', Icon: Banknote },
  { method: 'Card', Icon: CreditCard },
  { method: 'Apple Pay', Icon: Apple },
]

const FIELD =
  'flex h-11 items-center justify-between rounded-xl bg-white px-4 shadow-[0_1px_2px_rgba(17,17,18,0.04)] ring-1 ring-[#111112]/8'

const Field = ({ name, value }: { name: string; value: string }) => (
  <div className="flex flex-col gap-2">
    <Label muted>{name}</Label>
    <div className={FIELD}>
      <Label>{value}</Label>
    </div>
  </div>
)

/** The hosted checkout as it opens in Amsterdam, for something bought once. iDEAL only takes one-time purchases. */
export const CheckoutPreview = () => (
  <Window>
    <div className="flex w-full flex-col md:flex-row">
      <div className="flex flex-1 flex-col justify-between gap-10 p-6 md:p-10">
        <div className="flex flex-col gap-8">
          <div className="flex items-center gap-3">
            <span className="flex size-7 items-center justify-center rounded-full bg-[#111112] text-white">
              <Label>A</Label>
            </span>
            <Label>Acme</Label>
          </div>
          <Headline name="10,000 credits" value="€49.00" />
        </div>
        <div className="flex flex-col">
          <Row name="Subtotal" value="€40.50" muted />
          <Row name="VAT, 21%" value="€8.50" muted />
          <Row name="Total" value="€49.00" />
        </div>
      </div>
      <div className="flex flex-1 flex-col gap-6 border-[#ececec] p-6 max-md:border-t md:border-l md:p-10">
        <Field name="Email" value="sanne@example.com" />
        <div className="grid grid-cols-3 gap-2">
          {METHODS.map(({ method, Icon }, index) => (
            <div
              key={method}
              className={twMerge(
                'flex h-16 flex-col justify-between rounded-xl p-3',
                index === 0
                  ? 'bg-white shadow-[0_1px_2px_rgba(17,17,18,0.06),0_6px_16px_-8px_rgba(17,17,18,0.18)] ring-1 ring-[#111112]/10'
                  : 'bg-[#f0f0f0]',
              )}
            >
              <span className="flex items-center justify-between">
                <span
                  className={twMerge(
                    'flex size-4 *:size-4!',
                    index !== 0 && 'text-[#8a8b8d]',
                  )}
                >
                  <Icon size={16} strokeWidth={1.75} />
                </span>
                <span
                  className={
                    index === 0
                      ? 'size-3.5 rounded-full border-[4px] border-[#111112]'
                      : 'size-3.5 rounded-full border border-[#cfcfcf]'
                  }
                />
              </span>
              <Label muted={index !== 0}>{method}</Label>
            </div>
          ))}
        </div>
        <div className="flex flex-col gap-2">
          <Label muted>Billing address</Label>
          <div className={FIELD}>
            <Label>Netherlands</Label>
            <span className="text-[#8a8b8d]">
              <ChevronDown size={16} />
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2.5">
          <span className="size-4 rounded-[5px] bg-white ring-1 ring-[#111112]/15" />
          <Label muted>I&apos;m purchasing as a business</Label>
        </div>
        <Control tone="solid" className="mt-2 h-11">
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
              <State>Handled</State>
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
