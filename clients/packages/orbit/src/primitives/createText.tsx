import {
  type ComponentPropsWithoutRef,
  type CSSProperties,
  type ElementType,
  type JSX,
  type ReactNode,
  useId,
} from 'react'
import * as stylex from '@stylexjs/stylex'

import type { TextColorToken } from '../tokens/semantics.stylex'
import { textRoleStyles } from '../tokens/semantics.stylex'
import { resolveTypographyStyles } from '../utils/text-resolvers'
import {
  textAlignStyles,
  textLeadingStyles,
  textUtilityStyles,
  textWeightStyles,
  textWrapStyles,
} from '../utils/text-styles'
import type { TextElement, TypographyProps } from '../utils/text-types'
import type { ResponsiveValue } from '../utils/types'
import {
  applyFormatter,
  HEADING_FONT_FEATURES,
  isLegacyColor,
  LEGACY_COLOR_TOKENS,
  type LegacyTextProps,
  legacyColorStyle,
  renderLegacySkeleton,
  type TextColor,
  VARIANT_DEFAULT_TAG,
  VARIANT_DEFAULT_WRAP,
} from './text-legacy'

export type {
  TextColor,
  TextFormatter,
  TextStyleProps,
  TextVariant,
  TextWeight,
} from './text-legacy'

type TextOwnProps = Omit<TypographyProps, 'color'> &
  LegacyTextProps & {
    /**
     * Semantic text color token (`text-secondary`, `text-danger`, …), or one
     * of the legacy names (`muted`, `danger`, `inherit`, …).
     */
    color?: TextColor | ResponsiveValue<TextColorToken | 'inherit'>
    children?: ReactNode
  }

export type TextProps<E extends TextElement = 'p'> = TextOwnProps & {
  /** Underlying DOM element. Defaults to `p`. */
  as?: E
} & Omit<ComponentPropsWithoutRef<E>, keyof TextOwnProps | 'className' | 'as'>

type TextRootProps<E extends TextElement> = TextProps<E> & {
  style?: CSSProperties
  roleStyles?: ReadonlyArray<stylex.StyleXStyles | false>
}

function splitColor(color: TextOwnProps['color']): {
  legacy?: stylex.StyleXStyles
  token?: ResponsiveValue<TextColorToken | 'inherit'>
} {
  if (color === undefined) return { token: 'text-primary' }
  if (!isLegacyColor(color)) return { token: color }
  if (color === 'white' || color === 'black' || color === 'inherit') {
    return { legacy: legacyColorStyle(color) }
  }
  return { token: LEGACY_COLOR_TOKENS[color] }
}

export function TextRoot<E extends TextElement = 'p'>({
  as,
  roleStyles,
  variant,
  color,
  align,
  wrap,
  leading,
  weight,
  children,
  style,
  loading,
  placeholderText,
  placeholderNumberOfLines,
  lineThrough,
  monospace,
  tabularNums,
  truncate,
  formatter,
  fontSize,
  fontWeight,
  lineHeight,
  fontFamily,
  letterSpacing,
  textAlign,
  textWrap,
  fontVariantNumeric,
  textDecoration,
  lineClamp,
  ...props
}: TextRootProps<E>): JSX.Element {
  const scopeClass = `ds${useId().replace(/:/g, '')}`
  const resolvedVariant = variant ?? 'default'
  const Tag = (as ?? VARIANT_DEFAULT_TAG[resolvedVariant]) as ElementType
  const isHeading = resolvedVariant.startsWith('heading-')
  const legacyTruncate = lineClamp === undefined ? truncate : undefined
  const resolvedWrap =
    wrap ??
    (legacyTruncate || lineClamp !== undefined
      ? undefined
      : VARIANT_DEFAULT_WRAP[resolvedVariant])
  const colors = splitColor(color)

  const typography = resolveTypographyStyles(
    {
      fontSize,
      fontWeight,
      lineHeight,
      fontFamily,
      letterSpacing,
      color: colors.token,
      textAlign,
      textWrap,
      fontVariantNumeric,
      textDecoration,
      lineClamp,
    },
    scopeClass,
  )

  let content: ReactNode =
    formatter !== undefined &&
    (typeof children === 'string' || typeof children === 'number')
      ? applyFormatter(formatter, children)
      : children
  let loadingStyle: CSSProperties | undefined

  if (loading) {
    const skeleton = renderLegacySkeleton(
      placeholderNumberOfLines ?? 1,
      placeholderText ?? children ?? 'Loading...',
    )
    content = skeleton.content
    loadingStyle = skeleton.style
  }

  const roles =
    variant === undefined && roleStyles
      ? roleStyles
      : [textRoleStyles[resolvedVariant]]

  const stylexProps = stylex.props(
    ...roles,
    colors.legacy,
    align && textAlignStyles[align],
    resolvedWrap && textWrapStyles[resolvedWrap],
    leading && textLeadingStyles[leading],
    weight && textWeightStyles[weight],
    monospace && textUtilityStyles.monospace,
    tabularNums && textUtilityStyles.tabularNums,
    lineThrough && textUtilityStyles.lineThrough,
    legacyTruncate === true && textUtilityStyles.truncate,
    ...typography.stylexStyles,
  )

  const mergedStyle: CSSProperties = {
    ...stylexProps.style,
    ...(isHeading && { fontFeatureSettings: HEADING_FONT_FEATURES }),
    ...(typeof legacyTruncate === 'number'
      ? {
          display: '-webkit-box',
          WebkitLineClamp: legacyTruncate,
          WebkitBoxOrient: 'vertical',
          overflow: 'hidden',
        }
      : {}),
    ...typography.inlineStyle,
    ...style,
    ...loadingStyle,
  }

  const className =
    [stylexProps.className, typography.responsiveCSS ? scopeClass : null]
      .filter(Boolean)
      .join(' ') || undefined

  return (
    <>
      {typography.responsiveCSS && (
        <style dangerouslySetInnerHTML={{ __html: typography.responsiveCSS }} />
      )}
      <Tag className={className} style={mergedStyle} {...(props as object)}>
        {content}
      </Tag>
    </>
  )
}

function Text<E extends TextElement = 'p'>(props: TextProps<E>): JSX.Element {
  return <TextRoot {...props} />
}

Text.displayName = 'Text'

export function createText() {
  return Text
}

export { Text }
