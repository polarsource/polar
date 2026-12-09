import {
  type ComponentPropsWithoutRef,
  type CSSProperties,
  type ElementType,
  type JSX,
  type ReactNode,
  useId,
} from 'react'
import * as stylex from '@stylexjs/stylex'

import { resolveTypographyStyles } from '../utils/text-resolvers'
import { textBaseStyles } from '../utils/text-styles'
import type { TextElement, TypographyProps } from '../utils/text-types'

type TextOwnProps = TypographyProps & {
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

export function TextRoot<E extends TextElement = 'p'>({
  as,
  roleStyles,
  children,
  style,
  fontSize,
  fontWeight,
  lineHeight,
  fontFamily,
  letterSpacing,
  color,
  textAlign,
  textWrap,
  fontVariantNumeric,
  textDecoration,
  lineClamp,
  ...props
}: TextRootProps<E>): JSX.Element {
  const scopeClass = `ds${useId().replace(/:/g, '')}`
  const Tag = (as ?? 'p') as ElementType

  const typography = resolveTypographyStyles(
    {
      fontSize,
      fontWeight,
      lineHeight,
      fontFamily,
      letterSpacing,
      color: color ?? 'text-primary',
      textAlign,
      textWrap,
      fontVariantNumeric,
      textDecoration,
      lineClamp,
    },
    scopeClass,
  )

  const stylexProps = stylex.props(
    ...(roleStyles ?? [textBaseStyles.base]),
    ...typography.stylexStyles,
  )

  const mergedStyle: CSSProperties = {
    ...stylexProps.style,
    ...typography.inlineStyle,
    ...style,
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
        {children}
      </Tag>
    </>
  )
}
