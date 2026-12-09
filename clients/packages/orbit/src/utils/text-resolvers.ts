import type { TextColorToken } from '../tokens/semantics.stylex'
import { textColors } from '../tokens/semantics.stylex'
import type {
  FontFamilyToken,
  FontSizeToken,
  FontWeightToken,
  LetterSpacingToken,
  LineHeightToken,
} from '../tokens/value.stylex'
import {
  fontFamilies,
  fontSizes,
  fontWeights,
  letterSpacings,
  lineHeights,
} from '../tokens/value.stylex'
import { colorStyles } from './box-styles'
import type { ResolvedStyles } from './style-collector'
import { createStyleCollector } from './style-collector'
import {
  fontFamilyStyles,
  fontSizeStyles,
  fontVariantNumericStyles,
  letterSpacingStyles,
  lineClampDeclarations,
  lineClampStyles,
  textAlignStyles,
  textDecorationStyles,
  textLeadingStyles,
  textWeightStyles,
  textWrapStyles,
} from './text-styles'
import type { TypographyProps } from './text-types'

const identity = <T extends string>(v: T): string => v

export function resolveTypographyStyles(
  props: TypographyProps,
  scopeClass: string,
): ResolvedStyles {
  const { addTokenProp, addDeclarationsProp, build } = createStyleCollector()

  addTokenProp(
    fontSizeStyles,
    'font-size',
    props.fontSize,
    (v: FontSizeToken) => fontSizes[v] as string,
  )
  addTokenProp(
    textWeightStyles,
    'font-weight',
    props.fontWeight,
    (v: FontWeightToken) => fontWeights[v] as string,
  )
  addTokenProp(
    textLeadingStyles,
    'line-height',
    props.lineHeight,
    (v: LineHeightToken) => lineHeights[v] as string,
  )
  addTokenProp(
    fontFamilyStyles,
    'font-family',
    props.fontFamily,
    (v: FontFamilyToken) => fontFamilies[v] as string,
  )
  addTokenProp(
    letterSpacingStyles,
    'letter-spacing',
    props.letterSpacing,
    (v: LetterSpacingToken) => letterSpacings[v] as string,
  )
  addTokenProp(
    colorStyles,
    'color',
    props.color,
    (v: TextColorToken | 'inherit') =>
      v === 'inherit' ? v : (textColors[v] as string),
  )
  addTokenProp(textAlignStyles, 'text-align', props.textAlign, identity)
  addTokenProp(textWrapStyles, 'text-wrap', props.textWrap, identity)
  addTokenProp(
    fontVariantNumericStyles,
    'font-variant-numeric',
    props.fontVariantNumeric,
    identity,
  )
  addTokenProp(
    textDecorationStyles,
    'text-decoration',
    props.textDecoration,
    identity,
  )
  addDeclarationsProp(lineClampStyles, props.lineClamp, lineClampDeclarations)

  return build(scopeClass)
}
