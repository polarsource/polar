import type { Generator } from '@/services/billing-config/generate/contract'
import { python } from '@/services/billing-config/generate/python'
import { typescript } from '@/services/billing-config/generate/typescript'

export const GENERATORS = { py: python, ts: typescript } satisfies Record<
  string,
  Generator
>

export type GeneratedLanguage = keyof typeof GENERATORS

export const GENERATED_LANGUAGES = Object.keys(
  GENERATORS,
) as ReadonlyArray<GeneratedLanguage>
