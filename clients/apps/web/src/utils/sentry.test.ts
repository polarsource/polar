import type { ErrorEvent } from '@sentry/nextjs'
import { describe, expect, it } from 'vitest'
import { isInjectedScriptError, tracesSampler } from './sentry'

const event = (filenames: (string | undefined)[]): ErrorEvent => ({
  type: undefined,
  exception: {
    values: [
      {
        stacktrace: { frames: filenames.map((filename) => ({ filename })) },
      },
    ],
  },
})

describe('isInjectedScriptError', () => {
  it.each([
    ['extension executor', ['app:///executors/200.js'], true],
    ['wallet provider', ['app:///inpage.js', 'app:///inpage.js'], true],
    ['userscript', ['app:///userscript.html'], true],
    ['injected bundle', ['app:///out/mises_safe_injected.bundle.js'], true],
    ['our bundle', ['app:///_next/static/chunks/abc.js'], false],
    [
      'our bundle calling an injected script',
      ['app:///inpage.js', 'app:///_next/static/chunks/abc.js'],
      false,
    ],
    ['Stripe.js', ['app:///clover/stripe.js'], false],
    ['inline script in our page', ['app:///checkout/polar_c_abc'], false],
    ['frame without a filename', [undefined], false],
    ['no frames', [], false],
  ])('%s → %s', (_, filenames, expected) => {
    expect(isInjectedScriptError(event(filenames))).toBe(expected)
  })
})

describe('tracesSampler', () => {
  const sample = (name: string) =>
    tracesSampler({
      name,
      attributes: {},
      inheritOrSampleWith: (fallbackSampleRate: number) => fallbackSampleRate,
    })

  it.each([
    '/checkout/polar_c_123',
    '/checkout/polar_c_123/confirmation',
    'GET /checkout/[clientSecret]',
  ])('does not sample checkout span %s', (name) => {
    expect(sample(name)).toBe(0)
  })

  it.each([
    '/dashboard/acme/sales/checkouts/123',
    '/dashboard/acme/products/checkout-links',
    'GET /',
  ])('samples other span %s', (name) => {
    expect(sample(name)).toBe(0.1)
  })
})
