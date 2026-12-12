import type { TextColorToken } from '../tokens/semantics.stylex'
import type {
  FontFamilyToken,
  FontSizeToken,
  FontWeightToken,
  LetterSpacingToken,
  LineHeightToken,
} from '../tokens/value.stylex'
import type { ResponsiveValue } from './types'

export type TextElement =
  | 'p'
  | 'span'
  | 'label'
  | 'strong'
  | 'em'
  | 'small'
  | 'code'
  | 'div'
  | 'h1'
  | 'h2'
  | 'h3'
  | 'h4'
  | 'h5'
  | 'h6'

export type TextAlignValue = 'left' | 'center' | 'right' | 'justify'
export type TextWrapValue = 'wrap' | 'nowrap' | 'balance' | 'pretty'
export type FontVariantNumericValue =
  | 'normal'
  | 'tabular-nums'
  | 'proportional-nums'
  | 'lining-nums'
  | 'oldstyle-nums'
  | 'slashed-zero'
export type TextDecorationValue =
  | 'none'
  | 'underline'
  | 'line-through'
  | 'overline'

export interface TypographyProps {
  /** Type scale step, `1` (12px) to `12` (96px). */
  fontSize?: ResponsiveValue<FontSizeToken>
  fontWeight?: ResponsiveValue<FontWeightToken>
  lineHeight?: ResponsiveValue<LineHeightToken>
  fontFamily?: ResponsiveValue<FontFamilyToken>
  letterSpacing?: ResponsiveValue<LetterSpacingToken>
  /**
   * Semantic text color token, the same names Box's `color` takes, or
   * `inherit` to adopt the parent's color.
   */
  color?: ResponsiveValue<TextColorToken | 'inherit'>
  textAlign?: ResponsiveValue<TextAlignValue>
  textWrap?: ResponsiveValue<TextWrapValue>
  fontVariantNumeric?: ResponsiveValue<FontVariantNumericValue>
  textDecoration?: ResponsiveValue<TextDecorationValue>
  /** Clamp to this many lines. `1` is a single line with an ellipsis. */
  lineClamp?: ResponsiveValue<number>
}
