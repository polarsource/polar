import { useCallback, useEffect, useRef, useState } from 'react'

const clamp = (value: number, max: number) => Math.min(Math.max(value, 0), max)

/** The share of a step's scroll that its drawing takes. The rest of it holds still, so the step can be read. */
const DRAWN_BY = 0.7
/** The first step starts early, so the card never arrives empty. */
const HEAD_START = 0.6

/**
 * Walks through steps as the page scrolls past. The runway is taller than the card pinned inside it, and that extra
 * height is shared equally between the steps. The card gets `--step-0`, `--step-1` and so on, each from 0 to 1.
 */
export const useScrollSteps = (count: number) => {
  const runwayRef = useRef<HTMLDivElement>(null)
  const cardRef = useRef<HTMLDivElement>(null)
  const [current, setCurrent] = useState(0)

  /** Where the page is when the card pins, and how far it scrolls until it lets go. */
  const measure = useCallback(() => {
    const runway = runwayRef.current
    const card = cardRef.current
    if (!runway || !card) return null
    const pin = parseFloat(getComputedStyle(card).top) || 0
    return {
      start: runway.getBoundingClientRect().top + window.scrollY - pin,
      distance: runway.offsetHeight - card.offsetHeight,
    }
  }, [])

  useEffect(() => {
    const card = cardRef.current
    const runway = runwayRef.current
    if (!card || !runway) return
    let frame = 0

    const place = () => {
      frame = 0
      const range = measure()
      if (!range || range.distance <= 0) return
      const position = ((window.scrollY - range.start) / range.distance) * count
      for (let step = 0; step < count; step++) {
        const early = step === 0 ? HEAD_START : 0
        const along = clamp((position - step + early) / (DRAWN_BY + early), 1)
        card.style.setProperty(`--step-${step}`, along.toFixed(4))
      }
      setCurrent(clamp(Math.floor(position), count - 1))
    }
    const schedule = () => {
      frame ||= window.requestAnimationFrame(place)
    }

    const observer = new ResizeObserver(schedule)
    observer.observe(runway)
    window.addEventListener('scroll', schedule, { passive: true })
    return () => {
      observer.disconnect()
      window.removeEventListener('scroll', schedule)
      window.cancelAnimationFrame(frame)
    }
  }, [count, measure])

  const goTo = (step: number) => {
    const range = measure()
    if (!range) return
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    window.scrollTo({
      top: range.start + ((step + 0.85) / count) * range.distance,
      behavior: still ? 'auto' : 'smooth',
    })
  }

  return { runwayRef, cardRef, current, goTo }
}
