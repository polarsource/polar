'use client'

import { useMountTime } from '@polar-sh/ui/hooks/useMountTime'

export const CopyrightYear = () => {
  const year = useMountTime().getFullYear()
  return <span suppressHydrationWarning>{year}</span>
}
