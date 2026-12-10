import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ProductCheckoutPublic } from '../guards'
import {
  createCheckout,
  createFixedPrice,
  createUnitBasedPrice,
} from '../test-utils/makeCheckout'
import CheckoutUnitSelector from './CheckoutUnitSelector'
import { CheckoutTestProvider } from '../test-utils/CheckoutTestProvider'

const unitDefaults: Partial<ProductCheckoutPublic> = {
  amount: 3000,
  net_amount: 3000,
  tax_amount: null,
  total_amount: 3000,
  units: 3,
  min_units: null,
  max_units: null,
  product_price: createUnitBasedPrice({
    tiers: {
      type: 'volume',
      tiers: [{ bound: null, unit_amount: '1000' }],
    },
    minimum_units: 1,
    maximum_units: null,
  }),
}

function createUnitCheckout(
  overrides: Partial<ProductCheckoutPublic> = {},
): ProductCheckoutPublic {
  return createCheckout({ ...unitDefaults, ...overrides })
}

const noopUpdate = vi.fn().mockResolvedValue({} as ProductCheckoutPublic)

describe('CheckoutUnitSelector', () => {
  beforeEach(() => {
    noopUpdate.mockClear()
  })

  describe('returns null for non-unit-based pricing', () => {
    it('renders nothing for fixed price', () => {
      const checkout = createCheckout({
        product_price: createFixedPrice(),
      })

      const { container } = render(
        <CheckoutTestProvider checkout={checkout} update={noopUpdate}>
          <CheckoutUnitSelector />
        </CheckoutTestProvider>,
      )

      expect(container.innerHTML).toBe('')
    })
  })

  describe('layout', () => {
    it('renders the Units label without throwing', () => {
      const checkout = createUnitCheckout()

      render(
        <CheckoutTestProvider checkout={checkout} update={noopUpdate}>
          <CheckoutUnitSelector />
        </CheckoutTestProvider>,
      )

      expect(screen.getByText('Units')).toBeInTheDocument()
      expect(
        screen.getByLabelText('Click to edit unit count'),
      ).toHaveTextContent('3')
    })
  })

  describe('default layout', () => {
    it('increments the unit quantity', async () => {
      render(
        <CheckoutTestProvider
          checkout={createUnitCheckout()}
          update={noopUpdate}
        >
          <CheckoutUnitSelector />
        </CheckoutTestProvider>,
      )

      fireEvent.click(screen.getByLabelText('Increase units'))

      await waitFor(() => {
        expect(noopUpdate).toHaveBeenCalledWith({ units: 4 })
      })
    })

    it('updates a directly entered quantity', async () => {
      render(
        <CheckoutTestProvider
          checkout={createUnitCheckout()}
          update={noopUpdate}
        >
          <CheckoutUnitSelector />
        </CheckoutTestProvider>,
      )

      fireEvent.click(screen.getByLabelText('Click to edit unit count'))
      const input = screen.getByRole('textbox')
      fireEvent.change(input, { target: { value: '7' } })
      fireEvent.blur(input)

      await waitFor(() => {
        expect(noopUpdate).toHaveBeenCalledWith({ units: 7 })
      })
    })
  })

  describe('custom unit label', () => {
    it('title-cases the merchant plural noun', () => {
      const price = createUnitBasedPrice({
        unit_label: { en: { '=1': 'device', other: 'devices' } },
      })
      const checkout = createUnitCheckout({
        product_price: price,
        prices: { prod_1: [price] },
      })

      render(
        <CheckoutTestProvider checkout={checkout} update={noopUpdate}>
          <CheckoutUnitSelector />
        </CheckoutTestProvider>,
      )

      expect(screen.getByText('Devices')).toBeInTheDocument()
    })
  })

  describe('unit limit text', () => {
    it.each([
      [{ min_units: 2, max_units: null }, 'Minimum 2 licenses'],
      [{ min_units: null, max_units: 50 }, 'Maximum 50 licenses'],
      [{ min_units: 2, max_units: 50 }, '2 - 50 licenses'],
    ])('renders the limit for %o', (limits, text) => {
      const price = createUnitBasedPrice({
        unit_label: { en: { '=1': 'license', other: 'licenses' } },
      })
      const checkout = createUnitCheckout({
        ...limits,
        product_price: price,
        prices: { prod_1: [price] },
      })

      render(
        <CheckoutTestProvider checkout={checkout} update={noopUpdate}>
          <CheckoutUnitSelector />
        </CheckoutTestProvider>,
      )

      expect(screen.getByText(text)).toBeInTheDocument()
    })

    it('hides the limit when units are fixed', () => {
      const checkout = createUnitCheckout({ min_units: 5, max_units: 5 })

      render(
        <CheckoutTestProvider checkout={checkout} update={noopUpdate}>
          <CheckoutUnitSelector />
        </CheckoutTestProvider>,
      )

      expect(screen.queryByText(/5 - 5/)).not.toBeInTheDocument()
    })
  })
})
