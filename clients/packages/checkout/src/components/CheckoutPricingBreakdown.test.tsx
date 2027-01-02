import { schemas } from '@polar-sh/client'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  createBaseCheckout,
  createCheckout,
  createFixedPrice,
  createMeteredPrice,
  createSeatBasedPrice,
} from '../test-utils/makeCheckout'
import CheckoutPricingBreakdown from './CheckoutPricingBreakdown'

function getRowValue(label: string): string {
  const row = screen.getByTestId(`detail-row-${label}`)
  return within(row).getAllByRole('generic').pop()?.textContent?.trim() ?? ''
}

function createDiscountedCheckout({
  interval,
  intervalCount,
  discount,
  trial,
}: {
  interval: 'day' | 'week' | 'month' | 'year' | null
  intervalCount?: number
  discount: schemas['CheckoutPublic']['discount']
  trial?: boolean
}) {
  return interval
    ? createCheckout({
        amount: 999,
        discount_amount: 500,
        net_amount: 499,
        tax_amount: null,
        total_amount: 499,
        product: {
          ...createCheckout().product,
          recurring_interval: interval,
          recurring_interval_count: intervalCount ?? 1,
          is_recurring: true,
          meter_interval: null,
          meter_interval_count: null,
        },
        discount,
        ...(trial && {
          active_trial_interval: 'month',
          active_trial_interval_count: 1,
          trial_end: new Date('2026-04-05T00:00:00Z').toISOString(),
        }),
      })
    : createBaseCheckout({
        amount: 999,
        discount_amount: 500,
        net_amount: 499,
        tax_amount: null,
        total_amount: 499,
        discount,
      })
}

const onceDiscount = {
  id: 'disc_1',
  name: '50% off',
  type: 'percentage',
  duration: 'once',
  code: null,
  basis_points: 5000,
} satisfies schemas['CheckoutPublic']['discount']

const repeatingDiscount = (durationInMonths: number) =>
  ({
    id: 'disc_1',
    name: '50% off',
    type: 'percentage',
    duration: 'repeating',
    duration_in_months: durationInMonths,
    code: null,
    basis_points: 5000,
  }) satisfies schemas['CheckoutPublic']['discount']

describe('CheckoutPricingBreakdown', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  describe('basic product, no tax, no discount', () => {
    it('shows subtotal and total as the same amount', () => {
      const checkout = createBaseCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: null,
        total_amount: 999,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Subtotal')).toBe('$9.99')
      expect(getRowValue('Taxes')).toBe('—')
      expect(getRowValue('Total')).toBe('$9.99')
    })
  })

  describe('with exclusive taxes, no discount', () => {
    it('shows subtotal, tax amount, and total correctly', () => {
      const checkout = createBaseCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: 250,
        tax_behavior: 'exclusive',
        total_amount: 1249,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Subtotal')).toBe('$9.99')
      expect(getRowValue('Taxes')).toBe('$2.50')
      expect(getRowValue('Total')).toBe('$12.49')
    })
  })

  describe('with inclusive taxes', () => {
    it('shows "Taxes (included)" label', () => {
      const checkout = createBaseCheckout({
        amount: 999,
        net_amount: 799,
        tax_amount: 200,
        tax_behavior: 'inclusive',
        total_amount: 999,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Subtotal')).toBe('$9.99')
      expect(getRowValue('Taxes (included)')).toBe('$2')
      expect(getRowValue('Total')).toBe('$9.99')
    })

    it('shows the pre-discount subtotal when a discount is applied', () => {
      const checkout = createBaseCheckout({
        amount: 1000,
        discount_amount: 500,
        net_amount: 400,
        tax_amount: 100,
        tax_behavior: 'inclusive',
        total_amount: 500,
        discount: {
          id: 'disc_1',
          name: '50% off',
          type: 'percentage',
          duration: 'once',
          code: null,
          basis_points: 5000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Subtotal')).toBe('$10')
      expect(getRowValue('50% off')).toBe('-$5')
      expect(getRowValue('Taxable amount')).toBe('$4')
      expect(getRowValue('Taxes (included)')).toBe('$1')
      expect(getRowValue('Total')).toBe('$5')
    })
  })

  describe('with discount, no tax', () => {
    it('shows subtotal, discount, taxable amount, and total', () => {
      const checkout = createBaseCheckout({
        amount: 2000,
        discount_amount: 400,
        net_amount: 1600,
        tax_amount: null,
        total_amount: 1600,
        discount: {
          id: 'disc_1',
          name: '20% off',
          type: 'percentage',
          duration: 'once',
          code: null,
          basis_points: 2000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Subtotal')).toBe('$20')
      expect(getRowValue('20% off')).toBe('-$4')
      expect(screen.getByText('(-20%)')).toBeInTheDocument()
      expect(getRowValue('Taxable amount')).toBe('$16')
      expect(getRowValue('Taxes')).toBe('—')
      expect(getRowValue('Total')).toBe('$16')
    })

    it('isolates signed amounts so right-to-left layouts keep the sign in place', () => {
      const checkout = createBaseCheckout({
        amount: 2000,
        discount_amount: 400,
        net_amount: 1600,
        tax_amount: null,
        total_amount: 1600,
        discount: {
          id: 'disc_1',
          name: '20% off',
          type: 'percentage',
          duration: 'once',
          code: null,
          basis_points: 2000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByText('-$4')).toHaveAttribute('dir', 'auto')
      expect(screen.getByText('(-20%)')).toHaveAttribute('dir', 'auto')
    })
  })

  describe('with discount and taxes', () => {
    it('shows all breakdown rows correctly', () => {
      const checkout = createBaseCheckout({
        amount: 2000,
        discount_amount: 400,
        net_amount: 1600,
        tax_amount: 400,
        total_amount: 2000,
        discount: {
          id: 'disc_1',
          name: '20% off',
          type: 'percentage',
          duration: 'once',
          code: null,
          basis_points: 2000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Subtotal')).toBe('$20')
      expect(getRowValue('20% off')).toBe('-$4')
      expect(screen.getByText('(-20%)')).toBeInTheDocument()
      expect(getRowValue('Taxable amount')).toBe('$16')
      expect(getRowValue('Taxes')).toBe('$4')
      expect(getRowValue('Total')).toBe('$20')
    })
  })

  describe('zero tax (calculated)', () => {
    it('shows $0 for taxes, not em-dash', () => {
      const checkout = createBaseCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: 0,
        total_amount: 999,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Taxes')).toBe('$0')
    })
  })

  describe('free product', () => {
    it('renders nothing', () => {
      const checkout = createBaseCheckout({
        amount: 0,
        net_amount: 0,
        total_amount: 0,
        is_free_product_price: true,
      })

      const { container } = render(
        <CheckoutPricingBreakdown checkout={checkout} locale="en" />,
      )

      expect(container.innerHTML).toBe('')
    })
  })

  describe('100% discount', () => {
    it('shows $0 total', () => {
      const checkout = createBaseCheckout({
        amount: 999,
        discount_amount: 999,
        net_amount: 0,
        tax_amount: 0,
        total_amount: 0,
        discount: {
          id: 'disc_1',
          name: '100% off',
          type: 'percentage',
          duration: 'once',
          code: null,
          basis_points: 10000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Subtotal')).toBe('$9.99')
      expect(getRowValue('Total')).toBe('$0')
    })
  })

  describe('monthly recurring product', () => {
    it('shows "Every month" as total label', () => {
      const checkout = createCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: null,
        total_amount: 999,
        product: {
          ...createCheckout().product,
          recurring_interval: 'month',
          recurring_interval_count: 1,
          is_recurring: true,
          meter_interval: null,
          meter_interval_count: null,
        },
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByTestId('detail-row-Monthly')).toBeInTheDocument()
    })
  })

  describe('yearly recurring product', () => {
    it('shows "Every year" as total label', () => {
      const checkout = createCheckout({
        amount: 4999,
        net_amount: 4999,
        tax_amount: null,
        total_amount: 4999,
        product: {
          ...createCheckout().product,
          recurring_interval: 'year',
          recurring_interval_count: 1,
          is_recurring: true,
          meter_interval: null,
          meter_interval_count: null,
        },
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByTestId('detail-row-Yearly')).toBeInTheDocument()
    })
  })

  describe('fixed amount discount', () => {
    it('shows discount name without percentage', () => {
      const checkout = createBaseCheckout({
        amount: 2000,
        discount_amount: 500,
        net_amount: 1500,
        tax_amount: null,
        total_amount: 1500,
        discount: {
          id: 'disc_1',
          name: '$5 off',
          type: 'fixed',
          duration: 'once',
          code: null,
          amounts: { usd: 500 },
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('$5 off')).toBe('-$5')
    })
  })

  describe('discount end date on discount line', () => {
    it('shows "Until" date for once discount on monthly product', () => {
      const checkout = createCheckout({
        amount: 2000,
        discount_amount: 400,
        net_amount: 1600,
        tax_amount: null,
        total_amount: 1600,
        product: {
          ...createCheckout().product,
          recurring_interval: 'month',
          recurring_interval_count: 1,
          is_recurring: true,
          meter_interval: null,
          meter_interval_count: null,
        },
        discount: {
          id: 'disc_1',
          name: '20% off',
          type: 'percentage',
          duration: 'once',
          code: null,
          basis_points: 2000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByText(/^\(-20%\) Until/)).toBeInTheDocument()
    })

    it('shows "Until" date for repeating discount', () => {
      const checkout = createCheckout({
        amount: 2000,
        discount_amount: 400,
        net_amount: 1600,
        tax_amount: null,
        total_amount: 1600,
        product: {
          ...createCheckout().product,
          recurring_interval: 'month',
          recurring_interval_count: 1,
          is_recurring: true,
          meter_interval: null,
          meter_interval_count: null,
        },
        discount: {
          id: 'disc_1',
          name: '20% off',
          type: 'percentage',
          duration: 'repeating',
          duration_in_months: 3,
          code: null,
          basis_points: 2000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByText(/^\(-20%\) Until/)).toBeInTheDocument()
    })

    it('does not show "Until" for forever discount', () => {
      const checkout = createCheckout({
        amount: 2000,
        discount_amount: 400,
        net_amount: 1600,
        tax_amount: null,
        total_amount: 1600,
        product: {
          ...createCheckout().product,
          recurring_interval: 'month',
          recurring_interval_count: 1,
          is_recurring: true,
          meter_interval: null,
          meter_interval_count: null,
        },
        discount: {
          id: 'disc_1',
          name: '20% off',
          type: 'percentage',
          duration: 'forever',
          code: null,
          basis_points: 2000,
        } satisfies schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.queryByText(/Until/i)).not.toBeInTheDocument()
    })
  })

  describe('total row with a limited-time discount', () => {
    it('labels the recurring total as the first invoice without an interval suffix', () => {
      const checkout = createDiscountedCheckout({
        interval: 'month',
        discount: onceDiscount,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const row = screen.getByTestId('detail-row-First payment')
      expect(row).toHaveTextContent('$4.99')
      expect(row).not.toHaveTextContent('/ mo')
      expect(screen.queryByTestId('detail-row-Monthly')).not.toBeInTheDocument()
    })

    it('labels the trial total as total after trial, dated at the trial end', () => {
      const checkout = createDiscountedCheckout({
        interval: 'month',
        discount: onceDiscount,
        trial: true,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const row = screen.getByTestId('detail-row-Total after trial')
      expect(row).toHaveTextContent('Apr 5')
      expect(row).toHaveTextContent('$4.99')
      expect(
        screen.queryByTestId('detail-row-First payment'),
      ).not.toBeInTheDocument()
    })

    it('labels the total as first invoice for repeating discounts', () => {
      const checkout = createDiscountedCheckout({
        interval: 'month',
        discount: repeatingDiscount(3),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByTestId('detail-row-First payment')).toBeInTheDocument()
      expect(screen.queryByTestId('detail-row-Monthly')).not.toBeInTheDocument()
    })

    it('keeps the recurring total label for forever discounts', () => {
      const checkout = createDiscountedCheckout({
        interval: 'month',
        discount: {
          ...onceDiscount,
          duration: 'forever',
        } as schemas['CheckoutPublic']['discount'],
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const row = screen.getByTestId('detail-row-Monthly')
      expect(row).toHaveTextContent('$4.99')
      expect(row).toHaveTextContent('/ mo')
      expect(
        screen.queryByTestId('detail-row-First payment'),
      ).not.toBeInTheDocument()
    })

    it('shows a dated total after trial plus due today', () => {
      const checkout = createDiscountedCheckout({
        interval: 'month',
        discount: onceDiscount,
        trial: true,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByTestId('detail-row-Due today')).toHaveTextContent('$0')
      const afterTrial = screen.getByTestId('detail-row-Total after trial')
      expect(afterTrial).toHaveTextContent('Apr 5')
    })

    it('keeps the total label for one-time purchases', () => {
      const checkout = createDiscountedCheckout({
        interval: null,
        discount: onceDiscount,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Total')).toBe('$4.99')
      expect(
        screen.queryByTestId('detail-row-First payment'),
      ).not.toBeInTheDocument()
    })
  })

  describe('trial section', () => {
    it('shows the regular total row with trial active', () => {
      const checkout = createCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: null,
        total_amount: 999,
        active_trial_interval: 'month',
        active_trial_interval_count: 1,
        trial_end: new Date('2026-04-05T00:00:00Z').toISOString(),
        product: {
          ...createCheckout().product,
          recurring_interval: 'month',
          recurring_interval_count: 1,
          is_recurring: true,
          meter_interval: null,
          meter_interval_count: null,
        },
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByTestId('detail-row-Monthly')).toBeInTheDocument()
    })

    it('does not show "Total when trial ends" or "Total due today"', () => {
      const checkout = createBaseCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: null,
        total_amount: 999,
        active_trial_interval: 'month',
        active_trial_interval_count: 1,
        trial_end: new Date('2026-04-05T00:00:00Z').toISOString(),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(
        screen.queryByText('Total when trial ends'),
      ).not.toBeInTheDocument()
      expect(screen.queryByText('Total due today')).not.toBeInTheDocument()
    })

    it('shows "Until" for once discount on recurring product with trial', () => {
      const checkout = createDiscountedCheckout({
        interval: 'month',
        discount: onceDiscount,
        trial: true,
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.getByText(/Until/i)).toBeInTheDocument()
    })

    it('shows correct "Until" date for once discount on weekly billing', () => {
      const checkout = createDiscountedCheckout({
        interval: 'week',
        discount: onceDiscount,
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      const expected = new Date()
      expected.setDate(expected.getDate() + 7)
      const month = expected.toLocaleString('en', { month: 'short' })
      expect(
        screen.getByText(new RegExp(`Until ${month} ${expected.getDate()}`)),
      ).toBeInTheDocument()
    })

    it('shows correct "Until" date for once discount on daily billing', () => {
      const checkout = createDiscountedCheckout({
        interval: 'day',
        discount: onceDiscount,
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      const expected = new Date()
      expected.setDate(expected.getDate() + 1)
      const month = expected.toLocaleString('en', { month: 'short' })
      expect(
        screen.getByText(new RegExp(`Until ${month} ${expected.getDate()}`)),
      ).toBeInTheDocument()
    })

    it('hides "Until" for once discount on one-time product', () => {
      const checkout = createDiscountedCheckout({
        interval: null,
        discount: onceDiscount,
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.queryByText(/Until/i)).not.toBeInTheDocument()
    })

    it('hides "Until" when discount period is within one billing cycle (6mo on yearly)', () => {
      const checkout = createDiscountedCheckout({
        interval: 'year',
        discount: repeatingDiscount(6),
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.queryByText(/Until/i)).not.toBeInTheDocument()
    })

    it('shows "Until" when discount spans multiple cycles (6mo on monthly)', () => {
      const checkout = createDiscountedCheckout({
        interval: 'month',
        discount: repeatingDiscount(6),
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.getByText(/Until/i)).toBeInTheDocument()
    })

    it('shows "Until" for weekly billing with 1mo discount', () => {
      const checkout = createDiscountedCheckout({
        interval: 'week',
        discount: repeatingDiscount(1),
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.getByText(/Until/i)).toBeInTheDocument()
    })

    it('shows "Until" for daily billing with 1mo discount', () => {
      const checkout = createDiscountedCheckout({
        interval: 'day',
        discount: repeatingDiscount(1),
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.getByText(/Until/i)).toBeInTheDocument()
    })

    it('hides "Until" for every-30-days billing with 1mo discount', () => {
      vi.useFakeTimers()
      vi.setSystemTime(new Date('2026-04-15T00:00:00Z'))
      const checkout = createDiscountedCheckout({
        interval: 'day',
        intervalCount: 30,
        discount: repeatingDiscount(1),
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.queryByText(/Until/i)).not.toBeInTheDocument()
    })

    it('shows "Until" for every-4-weeks billing with 1mo discount', () => {
      vi.useFakeTimers()
      vi.setSystemTime(new Date('2026-05-15T00:00:00Z'))
      const checkout = createDiscountedCheckout({
        interval: 'week',
        intervalCount: 4,
        discount: repeatingDiscount(1),
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.getByText(/Until/i)).toBeInTheDocument()
    })

    it('shows "Until" for every-2-weeks billing with 1mo discount', () => {
      const checkout = createDiscountedCheckout({
        interval: 'week',
        intervalCount: 2,
        discount: repeatingDiscount(1),
      })
      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)
      expect(screen.getByText(/Until/i)).toBeInTheDocument()
    })
  })

  describe('metered prices in breakdown', () => {
    it('shows additional metered usage row', () => {
      const meteredPrice = createMeteredPrice({
        id: 'price_metered_1',
        meter: {
          external_id: null,
          id: 'meter_1',
          name: 'API Calls',
          unit: 'scalar' as const,
          custom_label: null,
          custom_multiplier: null,
        },
      })
      const checkout = createCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: null,
        total_amount: 999,
        prices: {
          prod_1: [createCheckout().product_price, meteredPrice],
        },
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(
        screen.queryByTestId('detail-row-API Calls'),
      ).not.toBeInTheDocument()

      fireEvent.click(
        screen.getByRole('button', {
          name: /additional metered charges may apply/i,
        }),
      )

      expect(screen.getByTestId('detail-row-API Calls')).toBeInTheDocument()
    })

    it('strikes through the original rate when a percentage discount is active', () => {
      const meteredPrice = createMeteredPrice({
        id: 'price_metered_1',
        unit_amount: '900',
        meter: {
          external_id: null,
          id: 'meter_1',
          name: 'Workspaces',
          unit: 'scalar' as const,
          custom_label: null,
          custom_multiplier: null,
        },
      })
      const checkout = createCheckout({
        amount: 999,
        discount_amount: 500,
        net_amount: 499,
        tax_amount: null,
        total_amount: 499,
        discount: {
          id: 'disc_1',
          name: 'half',
          type: 'percentage',
          duration: 'once',
          code: 'halfoff',
          basis_points: 5000,
        } satisfies schemas['CheckoutPublic']['discount'],
        prices: {
          prod_1: [createCheckout().product_price, meteredPrice],
        },
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      fireEvent.click(
        screen.getByRole('button', {
          name: /additional metered charges may apply/i,
        }),
      )

      const row = screen.getByTestId('detail-row-Workspaces')
      expect(row).toHaveTextContent('$9.00')
      expect(row).toHaveTextContent('$4.50')
      expect(within(row).getByText('$9.00')).toHaveClass('line-through')
    })

    it('does not strike through the rate for fixed-amount discounts', () => {
      const meteredPrice = createMeteredPrice({
        id: 'price_metered_1',
        unit_amount: '900',
        meter: {
          external_id: null,
          id: 'meter_1',
          name: 'Workspaces',
          unit: 'scalar' as const,
          custom_label: null,
          custom_multiplier: null,
        },
      })
      const checkout = createCheckout({
        amount: 999,
        discount_amount: 500,
        net_amount: 499,
        tax_amount: null,
        total_amount: 499,
        discount: {
          id: 'disc_1',
          name: '$5 off',
          type: 'fixed',
          duration: 'once',
          code: null,
          amounts: { usd: 500 },
        } satisfies schemas['CheckoutPublic']['discount'],
        prices: {
          prod_1: [createCheckout().product_price, meteredPrice],
        },
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      fireEvent.click(
        screen.getByRole('button', {
          name: /additional metered charges may apply/i,
        }),
      )

      const row = screen.getByTestId('detail-row-Workspaces')
      expect(row).toHaveTextContent('$9.00')
      expect(within(row).queryByText('$4.50')).not.toBeInTheDocument()
      expect(row.querySelector('.line-through')).toBeNull()
    })
  })

  describe('trial zero due today', () => {
    const trialCheckout = () =>
      createCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: null,
        total_amount: 999,
        product: {
          ...createCheckout().product,
          recurring_interval: 'month',
          is_recurring: true,
        },
        active_trial_interval: 'month',
        active_trial_interval_count: 1,
        trial_end: new Date('2026-04-05T00:00:00Z').toISOString(),
      })

    it('shows an emphasized due-today row and mutes the recurring total', () => {
      render(
        <CheckoutPricingBreakdown checkout={trialCheckout()} locale="en" />,
      )

      const dueTodayRow = screen.getByTestId('detail-row-Due today')
      expect(dueTodayRow).toHaveTextContent('$0')
      expect(dueTodayRow).toHaveClass('font-medium')
      expect(screen.getByTestId('detail-row-Monthly')).not.toHaveClass(
        'font-medium',
      )
    })

    it('keeps the emphasized recurring total without a trial', () => {
      render(
        <CheckoutPricingBreakdown
          checkout={createCheckout({
            ...trialCheckout(),
            active_trial_interval: null,
            active_trial_interval_count: null,
            trial_end: null,
          })}
          locale="en"
        />,
      )

      expect(
        screen.queryByTestId('detail-row-Due today'),
      ).not.toBeInTheDocument()
      expect(screen.getByTestId('detail-row-Monthly')).toHaveClass(
        'font-medium',
      )
    })
  })

  describe('volume seat pricing', () => {
    it('shows single seat row above subtotal', () => {
      const checkout = createCheckout({
        amount: 5000,
        net_amount: 5000,
        tax_amount: null,
        total_amount: 5000,
        seats: 10,
        product_price: createSeatBasedPrice({
          tiers: {
            type: 'volume',
            tiers: [{ bound: null, unit_amount: '500' }],
          },
          minimum_units: 1,
          maximum_units: null,
        }),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const row = screen.getByTestId('detail-row-10 seats')
      expect(row).toHaveTextContent('$5 per seat')
      expect(row).toHaveTextContent('$50')
    })
  })

  describe('graduated seat pricing', () => {
    it('shows a row per tier', () => {
      const checkout = createCheckout({
        amount: 14000,
        net_amount: 14000,
        tax_amount: null,
        total_amount: 14000,
        seats: 15,
        product_price: createSeatBasedPrice({
          tiers: {
            type: 'graduated',
            tiers: [
              { bound: 10, unit_amount: '1000' },
              { bound: null, unit_amount: '800' },
            ],
          },
          minimum_units: 1,
          maximum_units: null,
        }),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const tier1 = screen.getByTestId('detail-row-10 seats')
      expect(tier1).toHaveTextContent('$10 per seat')
      expect(tier1).toHaveTextContent('$100')

      const tier2 = screen.getByTestId('detail-row-5 seats')
      expect(tier2).toHaveTextContent('$8 per seat')
      expect(tier2).toHaveTextContent('$40')
    })

    it('shows single tier when seats fit in first tier', () => {
      const checkout = createCheckout({
        amount: 5000,
        net_amount: 5000,
        tax_amount: null,
        total_amount: 5000,
        seats: 5,
        product_price: createSeatBasedPrice({
          tiers: {
            type: 'graduated',
            tiers: [
              { bound: 10, unit_amount: '1000' },
              { bound: null, unit_amount: '800' },
            ],
          },
          minimum_units: 1,
          maximum_units: null,
        }),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const tier1 = screen.getByTestId('detail-row-5 seats')
      expect(tier1).toHaveTextContent('$10 per seat')
      expect(tier1).toHaveTextContent('$50')
      expect(screen.queryByTestId('detail-row-0 seats')).not.toBeInTheDocument()
    })
  })

  describe('included (free) seat tier', () => {
    it('renders "N seats included" without a price when the first tier is free', () => {
      const checkout = createCheckout({
        amount: 3000,
        net_amount: 3000,
        tax_amount: null,
        total_amount: 3000,
        seats: 8,
        product_price: createSeatBasedPrice({
          tiers: {
            type: 'graduated',
            tiers: [
              { bound: 5, unit_amount: '0' },
              { bound: null, unit_amount: '1000' },
            ],
          },
          minimum_units: 1,
          maximum_units: null,
        }),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const includedRow = screen.getByTestId('detail-row-5 seats included')
      expect(includedRow).not.toHaveTextContent('$')

      const paidRow = screen.getByTestId('detail-row-3 seats')
      expect(paidRow).toHaveTextContent('$10 per seat')
      expect(paidRow).toHaveTextContent('$30')
    })

    it('renders the free tier as included when the minimum is above its bound', () => {
      const checkout = createCheckout({
        amount: 7000,
        net_amount: 7000,
        tax_amount: null,
        total_amount: 7000,
        seats: 12,
        product_price: createSeatBasedPrice({
          tiers: {
            type: 'graduated',
            tiers: [
              { bound: 5, unit_amount: '0' },
              { bound: null, unit_amount: '1000' },
            ],
          },
          minimum_units: 10,
          maximum_units: null,
        }),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      const includedRow = screen.getByTestId('detail-row-5 seats included')
      expect(includedRow).not.toHaveTextContent('$')

      const paidRow = screen.getByTestId('detail-row-7 seats')
      expect(paidRow).toHaveTextContent('$70')
    })

    it('uses the singular "One seat included" when a single seat is free', () => {
      const checkout = createCheckout({
        amount: 1000,
        net_amount: 1000,
        tax_amount: null,
        total_amount: 1000,
        seats: 2,
        product_price: createSeatBasedPrice({
          tiers: {
            type: 'graduated',
            tiers: [
              { bound: 1, unit_amount: '0' },
              { bound: null, unit_amount: '1000' },
            ],
          },
          minimum_units: 1,
          maximum_units: null,
        }),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(
        screen.getByTestId('detail-row-One seat included'),
      ).toBeInTheDocument()
    })

    it('renders a priced row (not "included") when the free tier has no maximum', () => {
      const checkout = createCheckout({
        amount: 0,
        net_amount: 0,
        tax_amount: null,
        total_amount: 0,
        seats: 4,
        product_price: createSeatBasedPrice({
          tiers: {
            type: 'volume',
            tiers: [{ bound: null, unit_amount: '0' }],
          },
          minimum_units: 1,
          maximum_units: null,
        }),
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.queryByText(/seats included/i)).not.toBeInTheDocument()
      expect(screen.getByTestId('detail-row-4 seats')).toBeInTheDocument()
    })
  })

  describe('fixed + seat pricing', () => {
    const seatPrice = createSeatBasedPrice({
      id: 'price_seat',
      tiers: {
        type: 'volume',
        tiers: [{ bound: null, unit_amount: '2000' }],
      },
      minimum_units: 1,
      maximum_units: null,
    })

    it('shows a base price row above the seat rows', () => {
      const fixedPrice = createFixedPrice({
        id: 'price_fixed',
        price_amount: 2900,
      })
      const checkout = createCheckout({
        amount: 12900,
        net_amount: 12900,
        tax_amount: null,
        total_amount: 12900,
        seats: 5,
        product_price: seatPrice,
        prices: { prod_1: [fixedPrice, seatPrice] },
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(getRowValue('Base price')).toBe('$29')
      const seatRow = screen.getByTestId('detail-row-5 seats')
      expect(seatRow).toHaveTextContent('$20 per seat')
      expect(seatRow).toHaveTextContent('$100')
      expect(getRowValue('Subtotal')).toBe('$129')
      expect(getRowValue('Total')).toBe('$129')
    })

    it('does not show a base price row for seat-only pricing', () => {
      const checkout = createCheckout({
        amount: 5000,
        net_amount: 5000,
        tax_amount: null,
        total_amount: 5000,
        seats: 5,
        product_price: seatPrice,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(
        screen.queryByTestId('detail-row-Base price'),
      ).not.toBeInTheDocument()
    })

    it('does not show a base price row for fixed-only pricing', () => {
      const checkout = createBaseCheckout({
        amount: 999,
        net_amount: 999,
        tax_amount: null,
        total_amount: 999,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(
        screen.queryByTestId('detail-row-Base price'),
      ).not.toBeInTheDocument()
    })
  })

  describe('no currency set', () => {
    it('shows "Free" text', () => {
      const checkout = createBaseCheckout({
        amount: 0,
        net_amount: 0,
        total_amount: 0,
        currency: null as unknown as string,
      })

      render(<CheckoutPricingBreakdown checkout={checkout} locale="en" />)

      expect(screen.getByText('Free')).toBeInTheDocument()
    })
  })
})
