import { type RefObject, useEffect } from 'react'

/** How far down the page layers keep drifting. */
const REACH = 1200

/**
 * Publishes how far the page has scrolled as `--shift` on an element, so its layers can drift against each other
 * with `translate: 0 calc(var(--shift, 0px) * depth)`. Stays at rest for people who ask for less motion.
 */
export const useScrollShift = (target: RefObject<HTMLElement | null>) => {
  useEffect(() => {
    const el = target.current
    if (!el) return
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    let frame = 0
    const update = () => {
      frame = 0
      const shift = Math.min(Math.max(window.scrollY, 0), REACH)
      el.style.setProperty('--shift', `${shift}px`)
    }
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    const stop = () => {
      window.removeEventListener('scroll', onScroll)
      cancelAnimationFrame(frame)
      frame = 0
    }
    const sync = () => {
      stop()
      if (reduced.matches) {
        el.style.removeProperty('--shift')
        return
      }
      update()
      window.addEventListener('scroll', onScroll, { passive: true })
    }
    sync()
    reduced.addEventListener('change', sync)
    return () => {
      reduced.removeEventListener('change', sync)
      stop()
    }
  }, [target])
}
