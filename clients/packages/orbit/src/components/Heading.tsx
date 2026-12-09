import type { ComponentPropsWithoutRef, JSX, ReactNode } from 'react'

import { TextRoot } from '../primitives/createText'
import { headingSizeStyles, headingStyles } from '../utils/heading-styles'
import type { TypographyProps } from '../utils/text-types'

export type HeadingLevel = 1 | 2 | 3 | 4 | 5 | 6
export type HeadingSize = 'xxs' | 'xs' | 's' | 'm' | 'l' | 'xl' | '2xl'

type HeadingElement = `h${HeadingLevel}`

const LEVEL_DEFAULT_SIZE: Record<HeadingLevel, HeadingSize> = {
  1: '2xl',
  2: 'xl',
  3: 'l',
  4: 'm',
  5: 's',
  6: 'xs',
}

type HeadingOwnProps = TypographyProps & {
  /** Outline level, rendered as `h1`–`h6`. */
  level: HeadingLevel
  /** Visual size. Defaults from `level`; any typography prop overrides it. */
  size?: HeadingSize
  children?: ReactNode
}

export type HeadingProps = HeadingOwnProps &
  Omit<
    ComponentPropsWithoutRef<HeadingElement>,
    keyof HeadingOwnProps | 'className'
  >

export function Heading({ level, size, ...props }: HeadingProps): JSX.Element {
  const resolvedSize = size ?? LEVEL_DEFAULT_SIZE[level]
  return (
    <TextRoot
      {...props}
      as={`h${level}`}
      roleStyles={[headingSizeStyles[resolvedSize], headingStyles.base]}
    />
  )
}

Heading.displayName = 'Heading'
