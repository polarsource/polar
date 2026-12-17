import { useCustomerOrderPay } from '@/hooks/queries/customerPortal'
import { type Client } from '@polar-sh/client'
import type { Stripe } from '@stripe/stripe-js'
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  MAX_POLL_ATTEMPTS,
  POLL_INTERVAL_MS,
  useOrderPayment,
} from './useOrderPayment'

vi.mock('@/hooks/queries/customerPortal', () => ({
  useCustomerOrderPay: vi.fn(),
}))

const mutateAsync = vi.fn()
const getOrder = vi.fn()
const api = { GET: getOrder } as unknown as Client
const onSucceeded = vi.fn()

const payResponse = (metadata: Record<string, string> = {}) => ({
  data: { id: 'order-1', payment_processor_metadata: metadata },
  error: undefined,
})

const orderWithStatus = (status: string) => ({ data: { status } })

const renderPayment = () =>
  renderHook(() => useOrderPayment({ api, orderId: 'order-1', onSucceeded }))

const advancePolls = (count: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * count)
  })

describe('useOrderPayment', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    mutateAsync.mockReset()
    getOrder.mockReset()
    onSucceeded.mockReset()
    vi.mocked(useCustomerOrderPay).mockReturnValue({
      mutateAsync,
    } as unknown as ReturnType<typeof useCustomerOrderPay>)
  })

  afterEach(() => {
    vi.useRealTimers()
    window.history.replaceState(null, '', '/')
  })

  it('succeeds once the order is paid', async () => {
    mutateAsync.mockResolvedValue(payResponse())
    getOrder
      .mockResolvedValueOnce(orderWithStatus('pending'))
      .mockResolvedValue(orderWithStatus('paid'))
    const { result } = renderPayment()

    await act(() => result.current.pay(null, { paymentMethodId: 'pm_1' }))

    expect(mutateAsync).toHaveBeenCalledWith({
      id: 'order-1',
      body: {
        payment_method_id: 'pm_1',
        return_url: `${window.location.origin}/`,
      },
    })
    expect(result.current.state.status).toBe('confirming')

    await advancePolls(2)

    expect(result.current.state.status).toBe('succeeded')
    expect(onSucceeded).toHaveBeenCalledOnce()
  })

  it('handles the next action when the intent requires it', async () => {
    mutateAsync.mockResolvedValue(
      payResponse({
        intent_status: 'requires_action',
        intent_client_secret: 'pi_secret',
      }),
    )
    getOrder.mockResolvedValue(orderWithStatus('paid'))
    const handleNextAction = vi.fn().mockResolvedValue({})
    const stripe = { handleNextAction } as unknown as Stripe
    const { result } = renderPayment()

    await act(() => result.current.pay(stripe, { paymentMethodId: 'pm_1' }))

    expect(handleNextAction).toHaveBeenCalledWith({
      clientSecret: 'pi_secret',
    })
    await advancePolls(1)
    expect(result.current.state.status).toBe('succeeded')
  })

  it('fails without polling when the next action fails', async () => {
    mutateAsync.mockResolvedValue(
      payResponse({
        intent_status: 'requires_action',
        intent_client_secret: 'pi_secret',
      }),
    )
    const stripe = {
      handleNextAction: vi
        .fn()
        .mockResolvedValue({ error: { message: 'Authentication failed' } }),
    } as unknown as Stripe
    const { result } = renderPayment()

    await act(() => result.current.pay(stripe, { paymentMethodId: 'pm_1' }))
    await advancePolls(1)

    expect(result.current.state.status).toBe('failed')
    expect(getOrder).not.toHaveBeenCalled()
  })

  it('fails without polling when the intent needs a new payment method', async () => {
    mutateAsync.mockResolvedValue(
      payResponse({ intent_status: 'requires_payment_method' }),
    )
    const { result } = renderPayment()

    await act(() => result.current.pay(null, { paymentMethodId: 'pm_1' }))
    await advancePolls(1)

    expect(result.current.state.status).toBe('failed')
    expect(getOrder).not.toHaveBeenCalled()
  })

  it('fails without polling when the charge is declined after authentication', async () => {
    mutateAsync.mockResolvedValue(
      payResponse({
        intent_status: 'requires_action',
        intent_client_secret: 'pi_secret',
      }),
    )
    const stripe = {
      handleNextAction: vi.fn().mockResolvedValue({
        paymentIntent: {
          status: 'requires_payment_method',
          last_payment_error: { message: 'Your card was declined.' },
        },
      }),
    } as unknown as Stripe
    const { result } = renderPayment()

    await act(() => result.current.pay(stripe, { paymentMethodId: 'pm_1' }))
    await advancePolls(1)

    expect(result.current.state).toEqual({
      status: 'failed',
      error: 'Your card was declined.',
    })
    expect(getOrder).not.toHaveBeenCalled()
  })

  it('fails when the order reverts to draft', async () => {
    mutateAsync.mockResolvedValue(payResponse())
    getOrder.mockResolvedValue(orderWithStatus('draft'))
    const { result } = renderPayment()

    await act(() => result.current.pay(null, { paymentMethodId: 'pm_1' }))
    await advancePolls(1)

    expect(result.current.state.status).toBe('failed')
    expect(onSucceeded).not.toHaveBeenCalled()
  })

  it('clears a failure back to idle', async () => {
    mutateAsync.mockResolvedValue(payResponse())
    getOrder.mockResolvedValue(orderWithStatus('draft'))
    const { result } = renderPayment()

    await act(() => result.current.pay(null, { paymentMethodId: 'pm_1' }))
    await advancePolls(1)
    act(() => result.current.clearError())

    expect(result.current.state.status).toBe('idle')
  })

  it('fails after the polling cap while the order stays pending', async () => {
    mutateAsync.mockResolvedValue(payResponse())
    getOrder.mockResolvedValue(orderWithStatus('pending'))
    const { result } = renderPayment()

    await act(() => result.current.pay(null, { paymentMethodId: 'pm_1' }))
    await advancePolls(MAX_POLL_ATTEMPTS - 1)
    expect(result.current.state.status).toBe('confirming')

    await advancePolls(1)
    expect(result.current.state.status).toBe('failed')
    expect(getOrder).toHaveBeenCalledTimes(MAX_POLL_ATTEMPTS)
  })

  it('fails without polling when the customer dismisses the next action', async () => {
    mutateAsync.mockResolvedValue(
      payResponse({
        intent_status: 'requires_action',
        intent_client_secret: 'pi_secret',
      }),
    )
    const stripe = {
      handleNextAction: vi.fn().mockResolvedValue({
        paymentIntent: { status: 'requires_action' },
      }),
    } as unknown as Stripe
    const { result } = renderPayment()

    await act(() => result.current.pay(stripe, { paymentMethodId: 'pm_1' }))
    await advancePolls(1)

    expect(result.current.state).toEqual({
      status: 'failed',
      error: "Your payment wasn't completed. Try again.",
    })
    expect(getOrder).not.toHaveBeenCalled()
  })

  it('returns to the pay page without leftover redirect params', async () => {
    window.history.replaceState(
      null,
      '',
      '/acme/portal/orders/order-1/pay?customer_session_token=abc&redirect_status=failed&payment_intent=pi_1',
    )
    mutateAsync.mockResolvedValue(payResponse())
    getOrder.mockResolvedValue(orderWithStatus('pending'))
    const { result } = renderPayment()

    await act(() => result.current.pay(null, { paymentMethodId: 'pm_1' }))

    expect(mutateAsync.mock.calls[0][0].body.return_url).toBe(
      `${window.location.origin}/acme/portal/orders/order-1/pay?customer_session_token=abc`,
    )
  })

  describe('resume', () => {
    it('does nothing without a redirect', async () => {
      const retrievePaymentIntent = vi.fn()
      const stripe = { retrievePaymentIntent } as unknown as Stripe
      const { result } = renderPayment()

      await act(() => result.current.resume(stripe))

      expect(retrievePaymentIntent).not.toHaveBeenCalled()
      expect(result.current.state.status).toBe('idle')
    })

    it('confirms the order after the bank authorized the payment', async () => {
      window.history.replaceState(
        null,
        '',
        '/pay?customer_session_token=abc&payment_intent=pi_1&payment_intent_client_secret=pi_1_secret&redirect_status=succeeded',
      )
      getOrder.mockResolvedValue(orderWithStatus('paid'))
      const retrievePaymentIntent = vi
        .fn()
        .mockResolvedValue({ paymentIntent: { status: 'processing' } })
      const stripe = { retrievePaymentIntent } as unknown as Stripe
      const { result } = renderPayment()

      await act(() => result.current.resume(stripe))

      expect(retrievePaymentIntent).toHaveBeenCalledWith('pi_1_secret')
      expect(window.location.search).toBe('?customer_session_token=abc')
      expect(result.current.state.status).toBe('confirming')

      await advancePolls(1)
      expect(result.current.state.status).toBe('succeeded')
      expect(onSucceeded).toHaveBeenCalledOnce()
    })

    it('fails when the bank declined the setup', async () => {
      window.history.replaceState(
        null,
        '',
        '/pay?setup_intent=seti_1&setup_intent_client_secret=seti_1_secret&redirect_status=failed',
      )
      const retrieveSetupIntent = vi.fn().mockResolvedValue({
        setupIntent: {
          status: 'requires_payment_method',
          last_setup_error: { message: 'The authorization was declined.' },
        },
      })
      const stripe = { retrieveSetupIntent } as unknown as Stripe
      const { result } = renderPayment()

      await act(() => result.current.resume(stripe))
      await act(() => result.current.resume(stripe))

      expect(retrieveSetupIntent).toHaveBeenCalledOnce()
      expect(result.current.state).toEqual({
        status: 'failed',
        error: 'The authorization was declined.',
      })
      expect(getOrder).not.toHaveBeenCalled()
    })
  })
})
