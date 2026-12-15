import { STRIPE_JS_URL } from '@/utils/stripe'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { StripeEarlyInit } from './StripeEarlyInit'

vi.mock('@stripe/stripe-js', () => ({ loadStripe: vi.fn() }))

const runEarlyInit = () => {
  const container = document.createElement('div')
  container.innerHTML = renderToStaticMarkup(
    <StripeEarlyInit publishableKey="pk_live_a" />,
  )
  new Function(container.querySelector('script')!.textContent!)()
  return document.head.querySelector<HTMLScriptElement>(
    `script[src="${STRIPE_JS_URL}"]`,
  )!
}

describe('StripeEarlyInit', () => {
  afterEach(() => {
    delete window.__polarStripe
    delete (window as { Stripe?: unknown }).Stripe
    document.head.innerHTML = ''
  })

  it('removes the failed script tag so loadStripe can inject its own', async () => {
    const script = runEarlyInit()
    script.dispatchEvent(new Event('error'))

    await expect(window.__polarStripe!.promise).resolves.toBeNull()
    expect(script.isConnected).toBe(false)
  })

  it('removes the script tag when it loads without defining Stripe', async () => {
    const script = runEarlyInit()
    script.dispatchEvent(new Event('load'))

    await expect(window.__polarStripe!.promise).resolves.toBeNull()
    expect(script.isConnected).toBe(false)
  })

  it('creates the Stripe instance and keeps the tag on success', async () => {
    const instance = { stripe: true }
    ;(window as { Stripe?: unknown }).Stripe = () => instance
    const script = runEarlyInit()
    script.dispatchEvent(new Event('load'))

    await expect(window.__polarStripe!.promise).resolves.toBe(instance)
    expect(script.isConnected).toBe(true)
  })
})
