'use client'

import { m } from 'motion/react'
import type { ReactNode } from 'react'

// Text with light passing across it, for something still in progress.
export const ShimmerText = ({ children }: { children: ReactNode }) => (
  <m.span
    className="dark:from-polar-500 dark:via-polar-100 dark:to-polar-500 bg-linear-to-r from-gray-400 via-gray-800 to-gray-400 bg-size-[200%_100%] bg-clip-text text-transparent"
    initial={{ backgroundPosition: '200% 0%' }}
    animate={{ backgroundPosition: '-200% 0%' }}
    transition={{ duration: 2, ease: 'linear', repeat: Infinity }}
  >
    {children}
  </m.span>
)
