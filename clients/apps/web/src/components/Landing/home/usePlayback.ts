import { useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { useInView } from '@/hooks/useInView'

const FIRST = 500
const STEP = 1400
const HOLD = 5000

/**
 * Plays a session stage by stage while it is on screen, then moves on to the next one. It stops moving on once
 * someone picks a session, waits while `held`, and shows everything at once to those who ask for less motion.
 */
export const usePlayback = ({
  count,
  stages,
  held,
}: {
  count: number
  stages: number
  held: boolean
}) => {
  const { ref, inView } = useInView('-30% 0px')
  const still = useReducedMotion() ?? false
  const [{ current, stage }, setPlace] = useState({ current: 0, stage: 0 })
  const [chosen, setChosen] = useState(false)

  useEffect(() => {
    if (still || !inView) return
    const ended = stage >= stages
    if (ended && (chosen || held)) return
    const timer = window.setTimeout(
      () =>
        setPlace(
          ended
            ? { current: (current + 1) % count, stage: 0 }
            : { current, stage: stage + 1 },
        ),
      ended ? HOLD : stage === 0 ? FIRST : STEP,
    )
    return () => window.clearTimeout(timer)
  }, [still, inView, stage, stages, chosen, held, current, count])

  return {
    ref,
    current,
    stage: still ? stages : stage,
    choose: (index: number) => {
      setChosen(true)
      setPlace({ current: (index + count) % count, stage: 0 })
    },
  }
}
