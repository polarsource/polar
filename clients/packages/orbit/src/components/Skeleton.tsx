import * as stylex from '@stylexjs/stylex'
import type { JSX } from 'react'

import { Box } from './Box'

const pulse = stylex.keyframes({
  '0%, 100%': { opacity: 1 },
  '50%': { opacity: 0.5 },
})

const styles = stylex.create({
  pulse: {
    animationName: pulse,
    animationDuration: '2s',
    animationTimingFunction: 'cubic-bezier(0.4, 0, 0.6, 1)',
    animationIterationCount: 'infinite',
    '@media (prefers-reduced-motion: reduce)': {
      animationName: 'none',
    },
  },
})

const pulseClassName = stylex.props(styles.pulse).className

export interface SkeletonProps {
  /**
   * Text the single-line placeholder is sized to. It is never shown, only
   * measured, so the skeleton matches the width of the content it stands in
   * for. Defaults to "Loading...".
   */
  children?: string
  /** Number of lines. Above 1, renders full-width lines, the last at 60%. */
  lines?: number
}

const barProps = {
  as: 'span',
  display: 'block',
  borderRadius: 's',
  backgroundColor: 'background-card',
} as const

export function Skeleton({
  children = 'Loading...',
  lines = 1,
}: SkeletonProps): JSX.Element {
  if (lines > 1) {
    return (
      <Box as="span" display="block" aria-hidden>
        {Array.from({ length: lines }, (_, i) => (
          <Box
            as="span"
            key={i}
            display="flex"
            alignItems="center"
            height="1lh"
          >
            <Box
              {...barProps}
              height="1em"
              width={i === lines - 1 ? '60%' : '100%'}
              className={pulseClassName}
            />
          </Box>
        ))}
      </Box>
    )
  }

  return (
    <Box as="span" position="relative" display="inline-block" aria-hidden>
      <Box as="span" visibility="hidden">
        {children}
      </Box>
      <Box
        {...barProps}
        position="absolute"
        inset={0}
        className={pulseClassName}
      />
    </Box>
  )
}
