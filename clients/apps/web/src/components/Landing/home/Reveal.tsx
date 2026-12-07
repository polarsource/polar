'use client'

import { type ReactNode, useEffect, useRef, useState } from 'react'
import { twMerge } from 'tailwind-merge'

const HIDDEN = 'opacity-0 motion-reduce:opacity-100'

/** Fades a section in the first time it enters the viewport, and leaves it alone after that. */
export const Reveal = ({ children }: { children: ReactNode }) => {
  const ref = useRef<HTMLDivElement>(null)
  const [shown, setShown] = useState(false)

  useEffect(() => {
    const element = ref.current
    if (!element) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return
        setShown(true)
        observer.disconnect()
      },
      { rootMargin: '0px 0px -12% 0px' },
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  return (
    <div
      ref={ref}
      data-reveal
      className={twMerge(
        'w-full transition-opacity duration-1000 ease-out motion-reduce:transition-none',
        shown ? '' : HIDDEN,
      )}
    >
      {children}
    </div>
  )
}
