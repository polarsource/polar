import { describe, expect, it, vi } from 'vitest'

vi.mock('./config', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./config')>()
  return {
    ...actual,
    SUPPORTED_LOCALES: [...actual.SUPPORTED_LOCALES, 'zh-TW'],
  }
})

import {
  getLocaleDirection,
  getTranslationLocale,
  getTranslations,
  isAcceptedLocale,
  loadTranslations,
  SUPPORTED_LOCALES,
} from './index'

describe('isAcceptedLocale', () => {
  it('accepts a supported language', () => {
    expect(isAcceptedLocale('fr')).toBe(true)
  })

  it('accepts a region variant of a supported language', () => {
    expect(isAcceptedLocale('fr-CA')).toBe(true)
  })

  it('accepts a region-only supported locale', () => {
    expect(isAcceptedLocale('zh-TW')).toBe(true)
  })

  it('rejects another region of a region-only supported locale', () => {
    expect(isAcceptedLocale('zh-CN')).toBe(false)
  })

  it('rejects the bare language of a region-only supported locale', () => {
    expect(isAcceptedLocale('zh')).toBe(false)
  })

  it('rejects an unsupported language', () => {
    expect(isAcceptedLocale('xx')).toBe(false)
  })
})

describe('getTranslationLocale', () => {
  it('returns a region-only supported locale as is', () => {
    expect(getTranslationLocale('zh-TW' as never)).toBe('zh-TW')
  })
})

describe('getLocaleDirection', () => {
  it.each(['ar', 'ar-EG', 'he', 'he-IL', 'AR'])('is rtl for %s', (locale) => {
    expect(getLocaleDirection(locale)).toBe('rtl')
  })

  it.each([...SUPPORTED_LOCALES])(
    'is ltr for supported locale %s',
    (locale) => {
      expect(getLocaleDirection(locale)).toBe('ltr')
    },
  )

  it.each(['fa', 'ur', 'yi'])(
    'is ltr for right-to-left languages we do not ship (%s)',
    (locale) => {
      expect(getLocaleDirection(locale)).toBe('ltr')
    },
  )
})

describe('loadTranslations', () => {
  it('keeps English bundled without a load', () => {
    expect(getTranslations('en').checkout.footer.poweredBy).toBe('Powered by')
  })

  it('falls back to English until a locale is loaded', async () => {
    expect(getTranslations('sv-SE').checkout.footer.poweredBy).toBe(
      'Powered by',
    )
    const messages = await loadTranslations('sv-SE')
    expect(messages?.checkout?.footer?.poweredBy).toBeDefined()
    expect(getTranslations('sv-SE').checkout.footer.poweredBy).toBe(
      messages?.checkout?.footer?.poweredBy,
    )
  })

  it('returns no messages for English', async () => {
    expect(await loadTranslations('en-GB')).toBeNull()
  })
})
