import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@polar-sh/i18n', () => {
  const SUPPORTED_LOCALES: readonly string[] = ['en', 'fr', 'nl', 'zh-TW']
  return {
    DEFAULT_LOCALE: 'en',
    SUPPORTED_LOCALES,
    isAcceptedLocale: (value: string) => {
      if (SUPPORTED_LOCALES.includes(value)) return true
      const language = value.split('-')[0].toLowerCase()
      return SUPPORTED_LOCALES.includes(language)
    },
  }
})

const headerGet = vi.fn<(name: string) => string | null>()

vi.mock('next/headers', () => ({
  headers: () => ({ get: headerGet }),
}))

import {
  findMatchingLocaleInAcceptLanguageHeader,
  getBrowserLocale,
  parseAcceptLanguageHeader,
  resolveCheckoutLocale,
  resolveLocale,
} from './index'

describe('parseAcceptLanguageHeader', () => {
  it('returns [] for null', () => {
    expect(parseAcceptLanguageHeader(null)).toEqual([])
  })

  it('returns [] for empty string', () => {
    expect(parseAcceptLanguageHeader('')).toEqual([])
  })

  it('parses a single code with default q=1', () => {
    expect(parseAcceptLanguageHeader('fr')).toEqual([{ code: 'fr', q: 1 }])
  })

  it('sorts entries by descending q', () => {
    expect(parseAcceptLanguageHeader('fr;q=0.3,nl;q=0.9,en-CA;q=0.7')).toEqual([
      { code: 'nl', q: 0.9 },
      { code: 'en-CA', q: 0.7 },
      { code: 'fr', q: 0.3 },
    ])
  })
})

describe('getBrowserLocale', () => {
  it('returns the highest-priority accepted locale from the header', () => {
    expect(getBrowserLocale('fr;q=0.3,nl;q=0.9')).toBe('nl')
  })

  it('skips unaccepted codes and returns the first accepted one', () => {
    expect(getBrowserLocale('xx;q=0.9,fr;q=0.5')).toBe('fr')
  })

  it('returns null when no code is an accepted locale', () => {
    expect(getBrowserLocale('xx,zz;q=0.8')).toBeNull()
  })

  it('returns null when the header is absent', () => {
    expect(getBrowserLocale(null)).toBeNull()
  })
})

describe('findMatchingLocaleInAcceptLanguageHeader', () => {
  it('returns the header region variant sharing the target primary language', () => {
    expect(
      findMatchingLocaleInAcceptLanguageHeader('en-CA,fr;q=0.8', 'en-US'),
    ).toBe('en-CA')
  })

  it('returns null when no header code shares the target primary language', () => {
    expect(
      findMatchingLocaleInAcceptLanguageHeader('fr,nl;q=0.8', 'en-US'),
    ).toBeNull()
  })

  it('returns null when there is no match', () => {
    expect(findMatchingLocaleInAcceptLanguageHeader('xx', 'en-US')).toBeNull()
  })
})

describe('resolveLocale', () => {
  beforeEach(() => {
    headerGet.mockReset()
  })

  it('returns searchParamLocale when it is accepted', async () => {
    headerGet.mockReturnValue('nl')
    await expect(resolveLocale('fr', 'en-CA')).resolves.toBe('fr')
  })

  it('falls through to the header when searchParamLocale is unsupported', async () => {
    headerGet.mockReturnValue('nl')
    await expect(resolveLocale('xx')).resolves.toBe('nl')
  })

  it('returns the first accepted header code when no search param or checkout locale is given', async () => {
    headerGet.mockReturnValue('xx,fr;q=0.9')
    await expect(resolveLocale()).resolves.toBe('fr')
  })

  it('returns DEFAULT_LOCALE when nothing matches', async () => {
    headerGet.mockReturnValue('xx,yy;q=0.5')
    await expect(resolveLocale()).resolves.toBe('en')
  })

  it('overrides checkoutLocale with region within the same primary language', async () => {
    headerGet.mockReturnValue('en-US')
    await expect(resolveLocale(undefined, 'en-CA')).resolves.toBe('en-US')
  })

  it('keeps checkoutLocale when no header entry shares its primary language', async () => {
    headerGet.mockReturnValue('fr')
    await expect(resolveLocale(undefined, 'en-CA')).resolves.toBe('en-CA')
  })

  it('falls back to the header locale when checkoutLocale is unsupported', async () => {
    headerGet.mockReturnValue('nl')
    await expect(resolveLocale(undefined, 'xx')).resolves.toBe('nl')
  })

  it('returns a region-only searchParamLocale', async () => {
    headerGet.mockReturnValue('nl')
    await expect(resolveLocale('zh-TW')).resolves.toBe('zh-TW')
  })

  it('returns a region-only checkoutLocale', async () => {
    headerGet.mockReturnValue('nl')
    await expect(resolveLocale(undefined, 'zh-TW')).resolves.toBe('zh-TW')
  })

  it('returns a region-only header locale', async () => {
    headerGet.mockReturnValue('zh-CN,zh-TW;q=0.9,fr;q=0.8')
    await expect(resolveLocale()).resolves.toBe('zh-TW')
  })
})

describe('resolveCheckoutLocale', () => {
  beforeEach(() => {
    headerGet.mockReset()
    headerGet.mockReturnValue('nl')
  })

  it('uses searchParamLocale when localization is enabled', async () => {
    await expect(
      resolveCheckoutLocale(
        { locale: 'en', organization: { checkout_localization_enabled: true } },
        'fr',
      ),
    ).resolves.toBe('fr')
  })

  it('ignores searchParamLocale when localization is disabled', async () => {
    await expect(
      resolveCheckoutLocale(
        {
          locale: 'en',
          organization: { checkout_localization_enabled: false },
        },
        'fr',
      ),
    ).resolves.toBe('en')
  })
})
