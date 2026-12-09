import type { JSX } from 'react'

import { TextRoot, type TextProps } from '../primitives/TextRoot'
import type { TextElement } from '../utils/text-types'

export type { TextProps } from '../primitives/TextRoot'

export function Text<E extends TextElement = 'p'>(
  props: TextProps<E>,
): JSX.Element {
  return <TextRoot {...props} />
}

Text.displayName = 'Text'
