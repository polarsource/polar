import type { ReactNode } from 'react'

// Text with light passing across it, for something still in progress. Still
// for anyone who prefers reduced motion.
export const ShimmerText = ({ children }: { children: ReactNode }) => (
  <span className="dark:from-polar-500 dark:via-polar-100 dark:to-polar-500 [animation:shimmer_2s_linear_infinite] bg-linear-to-r from-gray-400 via-gray-800 to-gray-400 bg-size-[200%_100%] bg-clip-text text-transparent motion-reduce:[animation:none]">
    {children}
  </span>
)
