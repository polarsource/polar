import type { ErrorEvent } from '@sentry/nextjs'
import { describe, expect, it } from 'vitest'
import { isInjectedScriptError } from './sentry'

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
    ['Stripe.js', ['app:///clover/stripe.js'], false],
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
  ])('%s', (_, filenames, mechanismType, expected) => {
    expect(isInjectedScriptError(event(filenames, mechanismType))).toBe(
      expected,
    )
  })
})
