import type { Breadcrumb, ErrorEvent } from '@sentry/nextjs'
import { describe, expect, it } from 'vitest'
import {
  isExtensionTokenExpiredRejection,
  isInjectedFetchWrapperRejection,
  isInjectedScriptError,
} from './sentry'

const event = (
  filenames: (string | undefined)[],
  mechanismType?: string,
): ErrorEvent => ({
  type: undefined,
  exception: {
    values: [
      {
        mechanism: mechanismType
          ? { type: mechanismType, handled: false }
          : undefined,
        stacktrace: { frames: filenames.map((filename) => ({ filename })) },
      },
    ],
  },
})

const PUPPETEER_FRAME =
  'pptr:evaluate;file%3A%2F%2F%2FUsers%2Fdev%2F.npm%2F_npx%2Fabc%2Fnode_modules%2Fchrome-devtools-mcp%2Fout%2FDefault%2Fgen%2Fsrc%2Fthird_party%2Fbrowser.js%3A57%3A14407'
const OUR_CHUNK = 'app:///_next/static/chunks/0f1e2d3c4b5a6978.js'
const RAF_MECHANISM = 'auto.browser.browserapierrors.requestAnimationFrame'

describe('isInjectedScriptError', () => {
  it.each([
    ['extension executor', ['app:///executors/200.js'], true],
    ['wallet provider', ['app:///inpage.js', 'app:///inpage.js'], true],
    ['userscript', ['app:///userscript.html'], true],
    ['injected bundle', ['app:///out/mises_safe_injected.bundle.js'], true],
    [
      'automation script',
      ['app:///scripts/injectedScript.js', 'app:///scripts/injectedScript.js'],
      true,
    ],
    ['our bundle', ['app:///_next/static/chunks/abc.js'], false],
    [
      'our bundle calling an injected script',
      ['app:///inpage.js', 'app:///_next/static/chunks/abc.js'],
      false,
    ],
    ['other script under scripts/', ['app:///scripts/main.js'], false],
    ['Stripe.js', ['app:///endive/stripe.js'], false],
    ['inline script in our page', ['app:///checkout/polar_c_abc'], false],
    ['frame without a filename', [undefined], false],
    ['no frames', [], false],
  ])('%s → %s', (_, filenames, expected) => {
    expect(isInjectedScriptError(event(filenames))).toBe(expected)
  })

  it.each([
    ['Puppeteer script', [PUPPETEER_FRAME], undefined, true],
    [
      'Puppeteer callback wrapped by Sentry',
      [OUR_CHUNK, PUPPETEER_FRAME],
      RAF_MECHANISM,
      true,
    ],
    [
      'Puppeteer script calling our code',
      [OUR_CHUNK, PUPPETEER_FRAME, OUR_CHUNK],
      RAF_MECHANISM,
      false,
    ],
    [
      'our callback wrapped by Sentry',
      [OUR_CHUNK, OUR_CHUNK],
      RAF_MECHANISM,
      false,
    ],
    [
      'our code calling a Puppeteer script',
      [OUR_CHUNK, PUPPETEER_FRAME],
      undefined,
      false,
    ],
    [
      'our code calling a Puppeteer script, stack capped at 50 frames',
      [OUR_CHUNK, ...Array<string>(49).fill(PUPPETEER_FRAME)],
      RAF_MECHANISM,
      false,
    ],
    [
      'Stripe.js calling a Puppeteer script',
      ['app:///endive/stripe.js', PUPPETEER_FRAME],
      RAF_MECHANISM,
      false,
    ],
  ])('%s', (_, filenames, mechanismType, expected) => {
    expect(isInjectedScriptError(event(filenames, mechanismType))).toBe(
      expected,
    )
  })
})

describe('isInjectedFetchWrapperRejection', () => {
  const REJECTION_MECHANISM =
    'auto.browser.global_handlers.onunhandledrejection'
  const FETCH_WRAPPER = 'app:///frame_ant/frame_ant.js'
  const PREFETCH_URL =
    'https://polar.sh/dashboard/acme/analytics/events?source=system&_rsc=abc123'
  const POSTHOG_URL = 'https://polar.sh/ingest/e'
  const API_URL = 'https://api.polar.sh/v1/products/'
  const SERVER_ACTION_URL = 'https://polar.sh/dashboard/ingest/products'

  const wrappedStack = [OUR_CHUNK, OUR_CHUNK, FETCH_WRAPPER, FETCH_WRAPPER]

  const fetchBreadcrumb = (
    url: string,
    level: Breadcrumb['level'] = 'error',
  ): Breadcrumb => ({
    category: 'fetch',
    type: 'http',
    level,
    data: { method: 'GET', url },
  })

  const rejection = (
    filenames: string[],
    breadcrumbs: Breadcrumb[] | undefined,
    {
      message = 'Failed to fetch (polar.sh)',
      mechanismType = REJECTION_MECHANISM,
    } = {},
  ): ErrorEvent => {
    const base = event(filenames, mechanismType)
    base.exception!.values![0].value = message
    return { ...base, breadcrumbs }
  }

  it.each([
    [
      'Next.js prefetch',
      rejection(wrappedStack, [fetchBreadcrumb(PREFETCH_URL)]),
    ],
    ['PostHog', rejection(wrappedStack, [fetchBreadcrumb(POSTHOG_URL)])],
    [
      'wrapper installed after Sentry',
      rejection(
        [OUR_CHUNK, FETCH_WRAPPER, FETCH_WRAPPER, OUR_CHUNK],
        [fetchBreadcrumb(PREFETCH_URL)],
      ),
    ],
    [
      'later successful requests',
      rejection(wrappedStack, [
        fetchBreadcrumb(API_URL),
        fetchBreadcrumb(PREFETCH_URL),
        fetchBreadcrumb(API_URL, 'info'),
      ]),
    ],
  ])('drops a wrapped request: %s', (_, event) => {
    expect(isInjectedFetchWrapperRejection(event)).toBe(true)
  })

  it.each([
    [
      'failed fetch without an injected script',
      rejection([OUR_CHUNK, OUR_CHUNK], [fetchBreadcrumb(PREFETCH_URL)]),
    ],
    [
      'wrapped API request',
      rejection(
        wrappedStack,
        [fetchBreadcrumb(PREFETCH_URL), fetchBreadcrumb(API_URL)],
        { message: 'Failed to fetch (api.polar.sh)' },
      ),
    ],
    [
      'wrapped API request failing alongside a prefetch',
      rejection(
        wrappedStack,
        [fetchBreadcrumb(API_URL), fetchBreadcrumb(PREFETCH_URL)],
        { message: 'Failed to fetch (api.polar.sh)' },
      ),
    ],
    [
      'wrapped server action',
      rejection(wrappedStack, [fetchBreadcrumb(SERVER_ACTION_URL)]),
    ],
    [
      'wrapped server action failing alongside a prefetch',
      rejection(wrappedStack, [
        fetchBreadcrumb(SERVER_ACTION_URL),
        fetchBreadcrumb(PREFETCH_URL),
      ]),
    ],
    [
      'wrapped fetch we captured ourselves',
      rejection(wrappedStack, [fetchBreadcrumb(PREFETCH_URL)], {
        mechanismType: 'generic',
      }),
    ],
    [
      'other error through an injected script',
      rejection(wrappedStack, [fetchBreadcrumb(PREFETCH_URL)], {
        message: 'x is not a function',
      }),
    ],
    ['unknown request', rejection(wrappedStack, undefined)],
  ])('reports: %s', (_, event) => {
    expect(isInjectedFetchWrapperRejection(event)).toBe(false)
  })
})

describe('isExtensionTokenExpiredRejection', () => {
  const rejection = (
    serialized: unknown,
    value = 'Object captured as promise rejection with keys: code, message, status',
  ): ErrorEvent => ({
    type: undefined,
    exception: { values: [{ type: 'UnhandledRejection', value }] },
    extra: { __serialized__: serialized },
  })

  const tokenExpired = {
    code: 400,
    message: 'TOKEN_EXPIRED',
    status: 'INVALID_ARGUMENT',
  }

  it.each([
    ['extension token rejection', rejection(tokenExpired), true],
    [
      'extra keys',
      rejection(
        { ...tokenExpired, detail: 'x' },
        'Object captured as promise rejection with keys: code, detail, message, status',
      ),
      false,
    ],
    [
      'other message',
      rejection({ ...tokenExpired, message: 'NOT_FOUND' }),
      false,
    ],
    ['other code', rejection({ ...tokenExpired, code: 401 }), false],
    ['Polar API error', rejection({ error: 'BadRequest', detail: 'x' }), false],
    [
      'handled error with same extra',
      {
        ...rejection(tokenExpired),
        exception: { values: [{ type: 'Error', value: 'boom' }] },
      },
      false,
    ],
    [
      'no extra',
      {
        type: undefined,
        exception: { values: [{ type: 'UnhandledRejection', value: 'x' }] },
      } as ErrorEvent,
      false,
    ],
  ])('%s → %s', (_, event, expected) => {
    expect(isExtensionTokenExpiredRejection(event)).toBe(expected)
  })
})
