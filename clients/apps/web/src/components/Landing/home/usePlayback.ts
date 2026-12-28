import { useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { useInView } from '@/hooks/useInView'

const FIRST = 500
const STEP = 1400

/**
 * Plays a session stage by stage while it is on screen. Moving on is left to whoever shows the time passing, so the
 * two can never disagree. Everything shows at once to those who ask for less motion.
 */
export const usePlayback = ({
  count,
  stages,
}: {
  count: number
  stages: number
}) => {
  const { ref, inView } = useInView('-30% 0px')
  const still = useReducedMotion() ?? false
  const [{ current, stage }, setPlace] = useState({ current: 0, stage: 0 })

  useEffect(() => {
    if (still || !inView || stage >= stages) return
    const timer = window.setTimeout(
      () => setPlace({ current, stage: stage + 1 }),
      stage === 0 ? FIRST : STEP,
    )
    return () => window.clearTimeout(timer)
  }, [still, inView, stage, stages, current])

  return {
    ref,
    inView,
    current,
    stage: still ? stages : stage,
    choose: (index: number) =>
      setPlace({ current: (index + count) % count, stage: 0 }),
  }
}
