import { listenToParentMessages } from '@/test-utils/embed'
import { createCheckout } from '@polar-sh/checkout/test-utils'
import { API_VERSION } from '@polar-sh/client'
import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import {
  createBenefitGrant,
  customBenefit,
  renderConfirmation,
} from '@/test-utils/checkout'

describe('CheckoutConfirmation', () => {
  it('thanks the customer once the checkout has succeeded', () => {
    renderConfirmation()

    expect(screen.getByText('Thank you for your order!')).toBeInTheDocument()
    expect(
      screen.getByText('You now have access to Test Product.'),
    ).toBeInTheDocument()
  })

  it('shows processing until the checkout succeeds, then the success state', async () => {
    const { api } = renderConfirmation({ checkout: { status: 'confirmed' } })

    expect(screen.getByText('We are processing your order')).toBeInTheDocument()

    api.set({ status: 'succeeded' })
    api.emitCheckoutEvent({
      key: 'checkout.updated',
      payload: { status: 'succeeded' },
    })

    expect(
      await screen.findByText('Thank you for your order!'),
    ).toBeInTheDocument()
  })

  it('refetches the checkout with the API version the page was rendered with', async () => {
    const { api } = renderConfirmation({ checkout: { status: 'confirmed' } })

    api.set({ status: 'succeeded' })
    api.emitCheckoutEvent({
      key: 'checkout.updated',
      payload: { status: 'succeeded' },
    })

    await screen.findByText('Thank you for your order!')
    expect(api.requests).toContainEqual(
      expect.objectContaining({
        method: 'GET',
        path: '/v1/checkouts/client/polar_c_test',
        apiVersion: API_VERSION,
      }),
    )
  })

  it('sends the customer back to the checkout when it reopened', async () => {
    const { router, checkout } = renderConfirmation({
      checkout: { status: 'open' },
    })

    await waitFor(() => expect(router.push).toHaveBeenCalledWith(checkout.url))
  })

  it('does not redirect when disabled', async () => {
    const { router } = renderConfirmation({
      checkout: { status: 'open' },
      disabled: true,
    })

    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(router.push).not.toHaveBeenCalled()
  })

  it('explains a failed payment', () => {
    renderConfirmation({ checkout: { status: 'failed' } })

    expect(
      screen.getByText('A problem occurred while processing your order'),
    ).toBeInTheDocument()
  })

  it('sends the buyer to the paying app when a shared payment token needs authentication', () => {
    renderConfirmation({
      checkout: {
        status: 'confirmed',
        payment_processor_metadata: {
          intent_status: 'requires_action',
          intent_client_secret: 'pi_test_secret',
          intent_next_action_type: 'shared_payment_token_action',
        },
      },
    })

    expect(
      screen.getByText('Complete authentication in the app you used to pay.'),
    ).toBeInTheDocument()
    expect(screen.queryByText('Confirm payment')).not.toBeInTheDocument()
  })

  it('lists benefits as they are granted', async () => {
    const { api } = renderConfirmation({
      checkout: {
        product: { ...createCheckout().product, benefits: [customBenefit] },
      },
    })

    expect(await screen.findByText('Granting benefits...')).toBeInTheDocument()

    api.grantBenefits([createBenefitGrant()])
    api.emitCustomerEvent({ key: 'benefit.granted', payload: {} })

    expect(await screen.findByText('Community access')).toBeInTheDocument()
    await waitFor(() =>
      expect(
        screen.queryByText('Granting benefits...'),
      ).not.toBeInTheDocument(),
    )
  })

  it('refreshes the page once the customer session has expired', async () => {
    const { router } = renderConfirmation({
      checkout: {
        product: { ...createCheckout().product, benefits: [customBenefit] },
      },
      customerSessionExpired: true,
    })

    await waitFor(() => expect(router.refresh).toHaveBeenCalledTimes(1))
  })

  it('links embedded buyers without a session to the portal in a new tab', () => {
    const { api } = renderConfirmation({
      embed: true,
      customerSessionToken: null,
      checkout: {
        customer_email: 'jane@example.com',
        product: { ...createCheckout().product, benefits: [customBenefit] },
      },
    })

    expect(screen.getByText('Thank you for your order!')).toBeInTheDocument()
    const link = screen.getByRole('link', { name: 'Access your purchase' })
    expect(link).toHaveAttribute(
      'href',
      '/polar-penguin/portal/request?email=jane%40example.com',
    )
    expect(link).toHaveAttribute('target', '_blank')
    expect(screen.queryByText('Granting benefits...')).not.toBeInTheDocument()
    expect(api.requests).toHaveLength(0)
  })

  it('does not show the portal link outside embeds, which redirect there', async () => {
    const { router } = renderConfirmation({ customerSessionToken: null })

    expect(screen.queryByRole('link')).not.toBeInTheDocument()
    await waitFor(() =>
      expect(router.push).toHaveBeenCalledWith(
        expect.stringMatching(/^\/polar-penguin\/portal\/request/),
      ),
    )
  })

  it('reports an embedded success once when the confirmation remounts', async () => {
    const messages = listenToParentMessages()
    const options = {
      embed: true,
      customerSessionToken: null,
      checkout: {
        client_secret: 'polar_c_reported_once',
        embed_origin: window.location.origin,
      },
    }
    const successes = () =>
      messages.filter((message) => message.event === 'success')

    const first = renderConfirmation(options)
    await waitFor(() => expect(successes()).toHaveLength(1))
    first.unmount()

    const { router } = renderConfirmation(options)
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(successes()).toHaveLength(1)
    expect(router.push).not.toHaveBeenCalled()
  })

  it('does not link to the portal when the organization has none', () => {
    renderConfirmation({
      embed: true,
      customerSessionToken: null,
      checkout: {
        organization: {
          ...createCheckout().organization,
          has_hosted_portal: false,
        },
      },
    })

    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })
})
