import type { ComponentPropsWithoutRef, JSX, ReactNode } from 'react'

import { TextRoot } from '../primitives/createText'
import { headingSizeStyles, headingStyles } from '../utils/heading-styles'
import type { TypographyProps } from '../utils/text-types'

export type HeadingLevel = 1 | 2 | 3 | 4 | 5 | 6
export type HeadingSize = 'xxs' | 'xs' | 's' | 'm' | 'l' | 'xl' | '2xl'
export type HeadingInlineElement = 'p' | 'span' | 'div' | 'strong' | 'label'

const LEVEL_DEFAULT_SIZE: Record<HeadingLevel, HeadingSize> = {
  1: '2xl',
  2: 'xl',
  3: 'l',
  4: 'm',
  5: 's',
  6: 'xs',
}

const BALANCED_SIZES = new Set<HeadingSize>(['2xl', 'xl', 'l'])

type HeadingOwnProps = TypographyProps & {
  children?: ReactNode
} & (
    | {
        /** Outline level, rendered as `h1`–`h6`. */
        level: HeadingLevel
        /** Visual size. Defaults from `level`. */
        size?: HeadingSize
        as?: never
      }
    | {
        level?: never
        /** Visual size. */
        size: HeadingSize
        /**
         * Render heading styles on a non-heading element, for text that looks
         * like a heading but is not part of the document outline.
         */
        as: HeadingInlineElement
      }
  )

export type HeadingProps = HeadingOwnProps &
  Omit<
    ComponentPropsWithoutRef<'h1'>,
    keyof TypographyProps | 'children' | 'className'
  >

export function Heading({
  level,
  size,
  as,
  ...props
}: HeadingProps): JSX.Element {
  const resolvedSize = size ?? LEVEL_DEFAULT_SIZE[level ?? 2]
  const balanced =
    BALANCED_SIZES.has(resolvedSize) && props.lineClamp === undefined
  return (
    <TextRoot
      {...props}
      as={as ?? `h${level ?? 2}`}
      roleStyles={[
        headingSizeStyles[resolvedSize],
        headingStyles.base,
        balanced && headingStyles.balance,
      ]}
    />
  )
}

Heading.displayName = 'Heading'
