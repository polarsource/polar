import {
  createContext,
  createElement,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'

export {
  DEFAULT_LOCALE,
  getLocaleDirection,
  LOCALE_NAMES,
  SUPPORTED_LOCALES,
} from './config'
export type { AcceptedLocale, SupportedLocale, TextDirection } from './config'
export type { TranslateFn, TranslationKey, Translations } from './types'

import type { AcceptedLocale, SupportedLocale } from './config'
import { DEFAULT_LOCALE, SUPPORTED_LOCALES } from './config'
import type {
  DeepPartialLocale,
  LocaleShape,
  TranslateFn,
  Translations,
} from './types'

export function getTranslationLocale(locale: AcceptedLocale): SupportedLocale {
  if (SUPPORTED_LOCALES.includes(locale as SupportedLocale)) {
    return locale as SupportedLocale
  }
  const language = locale.split('-')[0].toLowerCase()
  if (SUPPORTED_LOCALES.includes(language as SupportedLocale)) {
    return language as SupportedLocale
  }
  return DEFAULT_LOCALE
}

export function isAcceptedLocale(value: string): value is AcceptedLocale {
  if (SUPPORTED_LOCALES.includes(value as SupportedLocale)) {
    return true
  }
  const language = value.split('-')[0].toLowerCase()
  return SUPPORTED_LOCALES.includes(language as SupportedLocale)
}

export function isSupportedLocale(locale: string): locale is SupportedLocale {
  return SUPPORTED_LOCALES.includes(locale as SupportedLocale)
}

import enMessages from './locales/en'

const en: Translations = enMessages satisfies LocaleShape<Translations>

export type LocaleMessages = DeepPartialLocale<LocaleShape<Translations>>

type LocaleLoader = () => Promise<{ default: LocaleMessages }>

const localeLoaders: Record<
  Exclude<SupportedLocale, typeof DEFAULT_LOCALE>,
  LocaleLoader
> = {
  nl: () => import('./locales/nl'),
  sv: () => import('./locales/sv'),
  fr: () => import('./locales/fr'),
  es: () => import('./locales/es'),
  de: () => import('./locales/de'),
  hu: () => import('./locales/hu'),
  it: () => import('./locales/it'),
  pt: () => import('./locales/pt'),
  'pt-PT': () => import('./locales/pt-PT'),
  ko: () => import('./locales/ko'),
  ja: () => import('./locales/ja'),
  tr: () => import('./locales/tr'),
  pl: () => import('./locales/pl'),
  'zh-TW': () => import('./locales/zh-TW'),
}

const isAtomicLeaf = (v: unknown): boolean => {
  if (v === null || typeof v !== 'object') return true
  if ('_mode' in v) return true
  const value = (v as { value?: unknown }).value
  if (typeof value === 'string') return true
  return false
}

const deepMerge = (base: unknown, override: unknown): unknown => {
  if (override === undefined) return base
  if (isAtomicLeaf(override) || isAtomicLeaf(base)) return override
  const result: Record<string, unknown> = {
    ...(base as Record<string, unknown>),
  }
  for (const key of Object.keys(override as Record<string, unknown>)) {
    result[key] = deepMerge(
      (base as Record<string, unknown>)[key],
      (override as Record<string, unknown>)[key],
    )
  }
  return result
}

const mergedCache = new Map<SupportedLocale, Translations>()
const pendingLoads = new Map<SupportedLocale, Promise<LocaleMessages | null>>()

const mergeTranslations = (
  locale: SupportedLocale,
  messages: LocaleMessages | null,
): Translations => {
  if (locale === DEFAULT_LOCALE || !messages) return en
  const cached = mergedCache.get(locale)
  if (cached) return cached
  const merged = deepMerge(en, messages) as Translations
  mergedCache.set(locale, merged)
  return merged
}

export function loadTranslations(
  locale: AcceptedLocale,
): Promise<LocaleMessages | null> {
  const translationLocale = getTranslationLocale(locale)
  if (translationLocale === DEFAULT_LOCALE) return Promise.resolve(null)
  let pending = pendingLoads.get(translationLocale)
  if (!pending) {
    pending = localeLoaders[translationLocale]().then(
      ({ default: messages }) => {
        mergeTranslations(translationLocale, messages)
        return messages
      },
    )
    pending.catch(() => pendingLoads.delete(translationLocale))
    pendingLoads.set(translationLocale, pending)
  }
  return pending
}

export function getTranslations(
  locale: AcceptedLocale = DEFAULT_LOCALE,
): Translations {
  return mergedCache.get(getTranslationLocale(locale)) ?? en
}

const pluralRulesCache = new Map<SupportedLocale, Intl.PluralRules>()

const getPluralRules = (locale: SupportedLocale): Intl.PluralRules => {
  let rules = pluralRulesCache.get(locale)
  if (!rules) {
    rules = new Intl.PluralRules(locale)
    pluralRulesCache.set(locale, rules)
  }
  return rules
}

const selectPluralTemplate = (
  pluralObj: Record<string, string>,
  count: number,
  locale: SupportedLocale,
): string => {
  return (
    pluralObj[`=${count}`] ??
    pluralObj[getPluralRules(locale).select(count)] ??
    pluralObj.other
  )
}

export const createTranslator = (
  locale: AcceptedLocale,
  translations: Translations = getTranslations(locale),
): TranslateFn => {
  const translationLocale = getTranslationLocale(locale)

  return ((key: string, interpolations?: Record<string, unknown>) => {
    const value = key
      .split('.')
      .reduce<unknown>(
        (obj, k) => (obj as Record<string, unknown>)[k],
        translations,
      )

    // Handle plural objects
    if (
      typeof value === 'object' &&
      value !== null &&
      '_mode' in value &&
      (value as { _mode: string })._mode === 'plural'
    ) {
      const pluralObj = value as Record<string, string>
      const count = (interpolations as { count: number })?.count ?? 0

      // Exact match (=0, =1, …), then the locale's CLDR category, then 'other'
      const template = selectPluralTemplate(pluralObj, count, translationLocale)

      // Replace # with count, then handle other interpolations
      let result = template.replace(/#/g, count.toString())

      if (interpolations) {
        result = result.replace(/\{([a-zA-Z0-9_]+)\}/g, (_, k) => {
          const val = interpolations[k]
          return val === undefined ? `{${k}}` : String(val)
        })
      }

      return result
    }

    // Handle annotated entries — extract the value string
    const template =
      typeof value === 'object' &&
      value !== null &&
      'value' in value &&
      typeof (value as { value: unknown }).value === 'string'
        ? (value as { value: string }).value
        : (value as string)

    if (!interpolations) {
      return template
    }

    return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (_, k) => {
      const val = interpolations[k]
      return val === undefined ? `{${k}}` : String(val)
    })
  }) as TranslateFn
}

type TranslationsContextValue = {
  locale: SupportedLocale
  translations: Translations
}

const TranslationsContext = createContext<TranslationsContextValue | null>(null)

export const TranslationsProvider = ({
  locale,
  messages,
  children,
}: {
  locale: AcceptedLocale
  messages: LocaleMessages | null
  children?: ReactNode
}) => {
  const value = useMemo(() => {
    const translationLocale = getTranslationLocale(locale)
    return {
      locale: translationLocale,
      translations: mergeTranslations(translationLocale, messages),
    }
  }, [locale, messages])
  return createElement(TranslationsContext.Provider, { value }, children)
}

export const useTranslations = (locale: AcceptedLocale): TranslateFn => {
  const translationLocale = getTranslationLocale(locale)
  const provided = useContext(TranslationsContext)
  const [, setLoadedLocale] = useState<SupportedLocale | null>(null)

  const translations =
    provided?.locale === translationLocale
      ? provided.translations
      : translationLocale === DEFAULT_LOCALE
        ? en
        : mergedCache.get(translationLocale)

  useEffect(() => {
    if (translations) return
    let cancelled = false
    loadTranslations(translationLocale).then(
      () => !cancelled && setLoadedLocale(translationLocale),
      () => {},
    )
    return () => {
      cancelled = true
    }
  }, [translationLocale, translations])

  return useMemo(
    () => createTranslator(translationLocale, translations ?? en),
    [translationLocale, translations],
  )
}
