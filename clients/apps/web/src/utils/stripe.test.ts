import type { Stripe } from '@stripe/stripe-js'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { fallbackStripe } = vi.hoisted(() => ({
  fallbackStripe: { fallback: true } as unknown as Stripe,
}))

vi.mock('@stripe/stripe-js', () => ({
  loadStripe: vi.fn(() => Promise.resolve(fallbackStripe)),
}))

const { loadStripe } = await import('@stripe/stripe-js')
const { loadCheckoutStripe } = await import('./stripe')

describe('loadCheckoutStripe', () => {
  afterEach(() => {
    delete window.__polarStripe
    vi.mocked(loadStripe).mockClear()
  })

  it('reuses the instance started by the checkout page', async () => {
    const earlyStripe = { early: true } as unknown as Stripe
    window.__polarStripe = {
      key: 'pk_live_a',
      promise: Promise.resolve(earlyStripe),
    }

    await expect(loadCheckoutStripe('pk_live_a')).resolves.toBe(earlyStripe)
    expect(loadStripe).not.toHaveBeenCalled()
  })

  it('falls back to loadStripe when the early load resolves null', async () => {
    window.__polarStripe = { key: 'pk_live_a', promise: Promise.resolve(null) }

    await expect(loadCheckoutStripe('pk_live_a')).resolves.toBe(fallbackStripe)
    expect(loadStripe).toHaveBeenCalledWith('pk_live_a', expect.anything())
  })

  it('falls back to loadStripe when the early load rejects', async () => {
    window.__polarStripe = {
      key: 'pk_live_a',
      promise: Promise.reject(new Error('blocked')),
    }

    await expect(loadCheckoutStripe('pk_live_a')).resolves.toBe(fallbackStripe)
    expect(loadStripe).toHaveBeenCalledWith('pk_live_a', expect.anything())
  })

  it('loads Stripe itself for another key', async () => {
    window.__polarStripe = { key: 'pk_live_a', promise: Promise.resolve(null) }

    await expect(loadCheckoutStripe('pk_live_b')).resolves.toBe(fallbackStripe)
    expect(loadStripe).toHaveBeenCalledWith('pk_live_b', expect.anything())
  })

  it('loads Stripe itself when the page did not start it', async () => {
    await expect(loadCheckoutStripe('pk_live_a')).resolves.toBe(fallbackStripe)
    expect(loadStripe).toHaveBeenCalledWith('pk_live_a', expect.anything())
  })
})
