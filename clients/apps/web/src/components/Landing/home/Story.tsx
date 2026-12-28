'use client'

import { useEffect, useRef, useState } from 'react'
import { Ground, SPLIT } from './ground'
import { StoryFlow } from './StoryFlow'

const STORY =
  'The new unit of business is usage. Every token, agent run and API call is something earned or spent. Polar counts each one, and the invoice follows.'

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

/** Why usage comes first, in one breath that darkens as it is read. */
export const Story = () => {
  const { ref, progress } = useReadProgress()
  const read = Math.round(progress * WORDS.length)

  return (
    <Ground id="story">
      <div className={SPLIT}>
        <div className="max-lg:hidden" />
        <div className="flex flex-col gap-12 md:gap-16">
          <div ref={ref}>
            <p className="font-display max-w-4xl text-[clamp(1.5rem,2.6vw,2.5rem)] leading-[1.2] tracking-[-0.015em] text-pretty">
              {WORDS.map((word, index) => (
                <span
                  key={index}
                  className={`transition-colors duration-500 motion-reduce:transition-none ${index < read ? 'text-[#111112]' : 'text-[#c9c9c9]'}`}
                >
                  {word}{' '}
                </span>
              ))}
            </p>
          </div>
          <StoryFlow />
        </div>
      </div>
    </Ground>
  )
}
