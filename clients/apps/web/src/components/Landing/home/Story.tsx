'use client'

import { useEffect, useRef, useState } from 'react'
import { Ground } from './ground'

const STORY =
  'Customers use your product. You get paid. Polar handles everything in between.'

const WORDS = STORY.split(' ')

/** How far the reader has come through the story, from none of it to all of it. */
const useReadProgress = () => {
  const ref = useRef<HTMLDivElement>(null)
  const [progress, setProgress] = useState(1)

  useEffect(() => {
    const element = ref.current
    if (!element) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let frame = 0
    const measure = () => {
      const { top, height } = element.getBoundingClientRect()
      const start = window.innerHeight * 0.85
      const end = window.innerHeight * 0.35
      const read = (start - top) / (start - end + height)
      setProgress(Math.min(1, Math.max(0, read)))
    }
    const schedule = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(measure)
    }
    measure()
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
    }
  }, [])

  return { ref, progress }
}

/** What Polar does, in one breath that darkens as it is read. */
export const Story = () => {
  const { ref, progress } = useReadProgress()
  const read = Math.round(progress * WORDS.length)

  return (
    <Ground
      id="story"
      className="flex justify-center pt-4 pb-24 text-center md:pt-16 md:pb-48"
    >
      <div ref={ref} className="max-w-7xl">
        <p className="font-display text-[clamp(1.875rem,4.3vw,3.75rem)] leading-[1.22] tracking-[-0.015em] text-balance">
          {WORDS.map((word, index) => (
            <span
              key={index}
              className={`transition-colors duration-500 motion-reduce:transition-none ${index < read ? 'text-[#111112]' : 'text-[#c9c9c9]'}`}
            >
              {word === 'Polar' && <br className="max-md:hidden" />}
              {word}{' '}
            </span>
          ))}
        </p>
      </div>
    </Ground>
  )
}
