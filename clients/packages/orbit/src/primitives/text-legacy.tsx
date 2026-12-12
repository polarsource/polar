import type { CSSProperties, ReactNode } from 'react'
import type * as stylex from '@stylexjs/stylex'

import type { TextColorToken } from '../tokens/semantics.stylex'
import { textColorStyles } from '../tokens/semantics.stylex'
import { formatNumber } from '../utils/format-number'
import type { TextElement } from '../utils/text-types'

export type TextVariant =
  | 'default'
  | 'title'
  | 'body'
  | 'label'
  | 'caption'
  | 'heading-2xl'
  | 'heading-xl'
  | 'heading-l'
  | 'heading-m'
  | 'heading-s'
  | 'heading-xs'
  | 'heading-xxs'

export type TextColor =
  | 'default'
  | 'muted'
  | 'disabled'
  | 'accent'
  | 'danger'
  | 'error'
  | 'warning'
  | 'success'
  | 'inverse'
  | 'white'
  | 'black'
  | 'inherit'

export type TextAlign = 'left' | 'center' | 'right' | 'justify'
export type TextWrap = 'wrap' | 'nowrap' | 'balance' | 'pretty'
export type TextLeading = 'none' | 'tight' | 'snug' | 'normal' | 'relaxed'
export type TextWeight = 'light' | 'book' | 'regular' | 'medium' | 'semibold'

export type TextStyleProps = {
  variant?: TextVariant
  color?: TextColor
  align?: TextAlign
  wrap?: TextWrap
  leading?: TextLeading
  weight?: TextWeight
}

export type TextFormatter =
  | 'number'
  | 'compact'
  | ((value: string | number) => string)

export type LegacyTextProps = Omit<TextStyleProps, 'color'> & {
  /** Legacy role preset. Prefer `<Heading>` or the typography props. */
  variant?: TextVariant
  /** Legacy. Prefer `textAlign`. */
  align?: TextAlign
  /** Legacy. Prefer `textWrap`. */
  wrap?: TextWrap
  /** Legacy. Prefer `lineHeight`. */
  leading?: TextLeading
  /** Legacy. Prefer `fontWeight`. */
  weight?: TextWeight
  /** Legacy. Prefer rendering `<Skeleton>`. */
  loading?: boolean
  /** Legacy. Prefer rendering `<Skeleton>`. */
  placeholderText?: string
  /** Legacy. Prefer rendering `<Skeleton lines={n}>`. */
  placeholderNumberOfLines?: number
  /** Legacy. Prefer `textDecoration="line-through"`. */
  lineThrough?: boolean
  /** Legacy. Prefer `fontFamily="mono"`. */
  monospace?: boolean
  /** Legacy. Prefer `fontVariantNumeric="tabular-nums"`. */
  tabularNums?: boolean
  /** Legacy. Prefer `lineClamp`. */
  truncate?: boolean | number
  /** Legacy. Prefer `formatNumber()`. */
  formatter?: TextFormatter
}

export const VARIANT_DEFAULT_TAG: Record<TextVariant, TextElement> = {
  default: 'p',
  title: 'p',
  body: 'p',
  label: 'p',
  caption: 'p',
  'heading-2xl': 'h1',
  'heading-xl': 'h2',
  'heading-l': 'h3',
  'heading-m': 'h4',
  'heading-s': 'h5',
  'heading-xs': 'h6',
  'heading-xxs': 'h6',
}

export const VARIANT_DEFAULT_WRAP: Partial<Record<TextVariant, TextWrap>> = {
  body: 'pretty',
  'heading-2xl': 'balance',
  'heading-xl': 'balance',
  'heading-l': 'balance',
}

export const LEGACY_COLOR_TOKENS: Record<
  Exclude<TextColor, 'white' | 'black' | 'inherit'>,
  TextColorToken
> = {
  default: 'text-primary',
  muted: 'text-secondary',
  disabled: 'text-disabled',
  accent: 'text-accent',
  danger: 'text-danger',
  error: 'text-danger',
  warning: 'text-warning',
  success: 'text-success',
  inverse: 'text-inverse',
}

export function isLegacyColor(value: unknown): value is TextColor {
  return (
    typeof value === 'string' &&
    (value in LEGACY_COLOR_TOKENS ||
      value === 'white' ||
      value === 'black' ||
      value === 'inherit')
  )
}

export function legacyColorStyle(
  color: 'white' | 'black' | 'inherit',
): stylex.StyleXStyles {
  return textColorStyles[color]
}

export function applyFormatter(
  formatter: TextFormatter,
  value: string | number,
): string {
  if (typeof formatter === 'function') return formatter(value)
  return formatNumber(value, formatter)
}

export const HEADING_FONT_FEATURES = "'ss07' 1, 'ss08' 1, 'liga' 0"

const SKELETON_CLASSES =
  'dark:bg-polar-700 animate-pulse rounded-sm bg-gray-100'

const renderMultiLineSkeleton = (lines: number): ReactNode =>
  Array.from({ length: lines }, (_, i) => (
    <span
      key={i}
      aria-hidden
      style={{
        display: 'flex',
        alignItems: 'center',
        height: '1lh',
      }}
    >
      <span
        className={SKELETON_CLASSES}
        style={{
          display: 'block',
          height: '1em',
          width: i === lines - 1 ? '60%' : '100%',
        }}
      />
    </span>
  ))

const renderSingleLineSkeleton = (placeholder: ReactNode): ReactNode => (
  <>
    <span style={{ visibility: 'hidden' }}>{placeholder}</span>
    <span
      aria-hidden
      className={SKELETON_CLASSES}
      style={{ position: 'absolute', inset: 0 }}
    />
  </>
)

export function renderLegacySkeleton(
  lines: number,
  placeholder: ReactNode,
): { content: ReactNode; style: CSSProperties | undefined } {
  if (lines > 1) {
    return { content: renderMultiLineSkeleton(lines), style: undefined }
  }
  return {
    content: renderSingleLineSkeleton(placeholder),
    style: { position: 'relative', display: 'inline-block' },
  }
}
