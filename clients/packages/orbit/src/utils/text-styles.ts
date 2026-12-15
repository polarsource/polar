// Text / typography atomic style maps — pure CSS prop→style maps, peer of
// box-styles.ts. `textAlignStyles` is shared by Box's `textAlign` prop and
// Text's `align` prop; the rest are Text-only. None of these encode design
// decisions, so they live here rather than in the token files.

import * as stylex from '@stylexjs/stylex'

import {
  fontFamilies,
  fontSizes,
  fontWeights,
  letterSpacings,
  lineHeights,
} from '../tokens/value.stylex'

export const textAlignStyles = stylex.create({
  left: { textAlign: 'left' },
  center: { textAlign: 'center' },
  right: { textAlign: 'right' },
  justify: { textAlign: 'justify' },
})

export const textWrapStyles = stylex.create({
  wrap: { textWrap: 'wrap' },
  nowrap: { textWrap: 'nowrap' },
  balance: { textWrap: 'balance' },
  pretty: { textWrap: 'pretty' },
})

export const textWeightStyles = stylex.create({
  light: { fontWeight: fontWeights.light },
  book: { fontWeight: fontWeights.book },
  regular: { fontWeight: fontWeights.regular },
  medium: { fontWeight: fontWeights.medium },
  semibold: { fontWeight: fontWeights.semibold },
})

export const textLeadingStyles = stylex.create({
  none: { lineHeight: lineHeights.none },
  tight: { lineHeight: lineHeights.tight },
  snug: { lineHeight: lineHeights.snug },
  normal: { lineHeight: lineHeights.normal },
  relaxed: { lineHeight: lineHeights.relaxed },
})

export const textUtilityStyles = stylex.create({
  monospace: { fontFamily: fontFamilies.mono },
  tabularNums: { fontVariantNumeric: 'tabular-nums' },
  lineThrough: { textDecoration: 'line-through' },
  truncate: {
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
  },
})

export const fontSizeStyles = stylex.create({
  1: { fontSize: fontSizes[1] },
  2: { fontSize: fontSizes[2] },
  3: { fontSize: fontSizes[3] },
  4: { fontSize: fontSizes[4] },
  5: { fontSize: fontSizes[5] },
  6: { fontSize: fontSizes[6] },
  7: { fontSize: fontSizes[7] },
  8: { fontSize: fontSizes[8] },
  9: { fontSize: fontSizes[9] },
  10: { fontSize: fontSizes[10] },
  11: { fontSize: fontSizes[11] },
  12: { fontSize: fontSizes[12] },
})

export const fontFamilyStyles = stylex.create({
  sans: { fontFamily: fontFamilies.sans },
  display: { fontFamily: fontFamilies.display },
  mono: { fontFamily: fontFamilies.mono },
})

export const letterSpacingStyles = stylex.create({
  tight: { letterSpacing: letterSpacings.tight },
  normal: { letterSpacing: letterSpacings.normal },
  wide: { letterSpacing: letterSpacings.wide },
})

export const fontVariantNumericStyles = stylex.create({
  normal: { fontVariantNumeric: 'normal' },
  'tabular-nums': { fontVariantNumeric: 'tabular-nums' },
  'proportional-nums': { fontVariantNumeric: 'proportional-nums' },
  'lining-nums': { fontVariantNumeric: 'lining-nums' },
  'oldstyle-nums': { fontVariantNumeric: 'oldstyle-nums' },
  'slashed-zero': { fontVariantNumeric: 'slashed-zero' },
})

export const textDecorationStyles = stylex.create({
  none: { textDecoration: 'none' },
  underline: { textDecoration: 'underline' },
  'line-through': { textDecoration: 'line-through' },
  overline: { textDecoration: 'overline' },
})

export const lineClampStyles = stylex.create({
  1: { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
  2: {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: 2,
    overflow: 'hidden',
  },
  3: {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: 3,
    overflow: 'hidden',
  },
  4: {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: 4,
    overflow: 'hidden',
  },
  5: {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: 5,
    overflow: 'hidden',
  },
  6: {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: 6,
    overflow: 'hidden',
  },
})

export function lineClampDeclarations(lines: number): Record<string, string> {
  if (lines <= 1) {
    return {
      display: 'block',
      WebkitLineClamp: 'none',
      overflow: 'hidden',
      textOverflow: 'ellipsis',
      whiteSpace: 'nowrap',
    }
  }
  return {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: String(lines),
    overflow: 'hidden',
    whiteSpace: 'normal',
  }
}
