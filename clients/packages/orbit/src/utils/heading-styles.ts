import * as stylex from '@stylexjs/stylex'

import {
  fontFamilies,
  fontSizes,
  fontWeights,
  letterSpacings,
  lineHeights,
} from '../tokens/value.stylex'

const md = '@media (min-width: 768px)'

export const headingStyles = stylex.create({
  base: {
    fontWeight: fontWeights.regular,
    fontFeatureSettings: "'ss07' 1, 'ss08' 1, 'liga' 0",
  },
})

export const headingSizeStyles = stylex.create({
  '2xl': {
    fontFamily: fontFamilies.display,
    textWrap: 'balance',
    fontSize: { default: fontSizes[10], [md]: fontSizes[12] },
    lineHeight: lineHeights.none,
    letterSpacing: letterSpacings.normal,
  },
  xl: {
    fontFamily: fontFamilies.display,
    textWrap: 'balance',
    fontSize: { default: fontSizes[9], [md]: fontSizes[11] },
    lineHeight: lineHeights.none,
    letterSpacing: letterSpacings.normal,
  },
  l: {
    fontFamily: fontFamilies.display,
    textWrap: 'balance',
    fontSize: { default: fontSizes[8], [md]: fontSizes[9] },
    lineHeight: lineHeights.tight,
    letterSpacing: letterSpacings.normal,
  },
  m: {
    fontFamily: fontFamilies.sans,
    fontSize: { default: fontSizes[7], [md]: fontSizes[8] },
    lineHeight: lineHeights.tight,
    letterSpacing: letterSpacings.normal,
  },
  s: {
    fontFamily: fontFamilies.sans,
    fontSize: { default: fontSizes[6], [md]: fontSizes[7] },
    lineHeight: lineHeights.snug,
    letterSpacing: letterSpacings.normal,
  },
  xs: {
    fontFamily: fontFamilies.sans,
    fontSize: { default: fontSizes[5], [md]: fontSizes[6] },
    lineHeight: lineHeights.snug,
  },
  xxs: {
    fontFamily: fontFamilies.sans,
    fontSize: { default: fontSizes[4], [md]: fontSizes[5] },
    lineHeight: lineHeights.snug,
  },
})
