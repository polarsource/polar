import { type Client, type schemas } from '@polar-sh/client'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { OrderPaymentForm } from './OrderPaymentForm'

vi.mock('@/hooks/queries/customerPortal', () => ({
  useCustomerOrderPay: () => ({ mutateAsync: vi.fn() }),
  useCustomerOrderUpdate: () => ({ mutateAsync: vi.fn(), isPending: false }),
}))

vi.mock('@stripe/react-stripe-js', () => ({
  useStripe: () => ({}),
  useElements: () => ({}),
  PaymentElement: () => null,
}))

const completeAddress: schemas['Address'] = {
  line1: '1 Main St',
  line2: null,
  postal_code: '10001',
  city: 'New York',
  state: 'US-NY',
  country: 'US',
}

const buildOrder = (
  billingAddress: schemas['CustomerOrder']['billing_address'],
) =>
  ({
    id: 'order-1',
    status: 'draft',
    currency: 'usd',
    due_amount: 1000,
    is_payment_required: true,
    is_payment_setup_required: false,
    billing_name: 'Jane Doe',
    billing_address: billingAddress,
    tax_id: null,
  }) as unknown as schemas['CustomerOrder']

const customer = {
  name: 'Jane Doe',
  email: 'jane@example.com',
} as schemas['CustomerPortalCustomer']

const savedCard = {
  id: 'pm_1',
  type: 'card',
  method_metadata: {
    brand: 'visa',
    last4: '4242',
    exp_month: 1,
    exp_year: 2030,
  },
} as unknown as schemas['CustomerPaymentMethod']

const renderForm = (
  order: schemas['CustomerOrder'],
  savedPaymentMethods: schemas['CustomerPaymentMethod'][],
  portalCustomer: schemas['CustomerPortalCustomer'] = customer,
) =>
  render(
    <OrderPaymentForm
      api={{} as Client}
      order={order}
      customer={portalCustomer}
      savedPaymentMethods={savedPaymentMethods}
      onOrderUpdated={vi.fn()}
      onSucceeded={vi.fn()}
    />,
  )

const payButton = () => screen.getByRole('button', { name: /^Pay / })

describe('OrderPaymentForm', () => {
  it('keeps the pay button disabled until a saved card is chosen', () => {
    renderForm(buildOrder(completeAddress), [savedCard])

    expect(payButton()).toBeDisabled()

    fireEvent.click(screen.getByText(/4242/))

    expect(payButton()).toBeEnabled()
  })

  it("preselects the customer's default card", () => {
    renderForm(buildOrder(completeAddress), [savedCard], {
      ...customer,
      default_payment_method_id: savedCard.id,
    })

    expect(payButton()).toBeEnabled()
  })

  it('keeps the pay button disabled while the billing address is incomplete', () => {
    renderForm(buildOrder({ ...completeAddress, postal_code: null }), [
      savedCard,
    ])

    fireEvent.click(screen.getByText(/4242/))

    expect(payButton()).toBeDisabled()
  })

  it('lists and selects a saved non-card payment method', () => {
    const amazonPay = {
      id: 'pm_2',
      type: 'amazon_pay',
      method_metadata: {},
    } as unknown as schemas['CustomerPaymentMethod']
    renderForm(buildOrder(completeAddress), [savedCard, amazonPay])

    expect(payButton()).toBeDisabled()

    fireEvent.click(screen.getByText('Amazon Pay'))

    expect(payButton()).toBeEnabled()
  })

  it('drops a selected method that the updated order no longer accepts', () => {
    const amazonPay = {
      id: 'pm_2',
      type: 'amazon_pay',
      method_metadata: {},
    } as unknown as schemas['CustomerPaymentMethod']
    const order = buildOrder(completeAddress)
    const { rerender } = renderForm(order, [savedCard, amazonPay])

    fireEvent.click(screen.getByText('Amazon Pay'))
    rerender(
      <OrderPaymentForm
        api={{} as Client}
        order={order}
        customer={customer}
        savedPaymentMethods={[savedCard]}
        onOrderUpdated={vi.fn()}
        onSucceeded={vi.fn()}
      />,
    )

    expect(payButton()).toBeDisabled()
  })

  it('enables the pay button with a new card and complete billing details', () => {
    renderForm(buildOrder(completeAddress), [])

    expect(payButton()).toBeEnabled()
  })
})
