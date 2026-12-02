'use client'

import { ShimmerText } from '@/components/Shared/ShimmerText'
import { SpinnerNoMargin, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check } from '@polar-sh/orbit/icons'
import { AnimatePresence, m } from 'motion/react'
import { useEffect, useState } from 'react'

// How long each status after the first holds before the next.
const STEP_MS = 1100
// How long the last status holds before the flow moves on.
const DONE_MS = 1400

const EASE_OUT = [0, 0, 0, 1] as const
const EASE_IN = [0.3, 0, 1, 1] as const

// What's being set up, one status at a time, each replacing the last. The
// first waits on the real work; the rest follow at a steady pace once it's
// done.
export const LaunchSequence = ({
  statuses,
  ready,
  onDone,
}: {
  statuses: string[]
  // Whether the work behind the first status has finished.
  ready: boolean
  onDone: () => void
}) => {
  const [current, setCurrent] = useState(0)
  const finished = current >= statuses.length - 1
  const done = finished && ready

  useEffect(() => {
    if (!ready) return
    const timeout = setTimeout(
      () => (finished ? onDone() : setCurrent((index) => index + 1)),
      finished ? DONE_MS : STEP_MS,
    )
    return () => clearTimeout(timeout)
  }, [ready, finished, current, onDone])

  return (
    <Box
      role="status"
      width="100%"
      justifyContent="center"
      paddingHorizontal="l"
    >
      <AnimatePresence mode="wait">
        <m.div
          key={statuses[current]}
          initial={{ opacity: 0, y: 6 }}
          animate={{
            opacity: 1,
            y: 0,
            transition: { duration: 0.48, ease: EASE_OUT },
          }}
          exit={{
            opacity: 0,
            y: -6,
            transition: { duration: 0.32, ease: EASE_IN },
          }}
        >
          <Box alignItems="center" columnGap="m">
            <Box
              width={16}
              height={16}
              flexShrink={0}
              alignItems="center"
              justifyContent="center"
              color="text-tertiary"
            >
              {done ? (
                <Check size={14} />
              ) : (
                <SpinnerNoMargin className="size-3.5" />
              )}
            </Box>
            <Text variant="body">
              {done ? (
                statuses[current]
              ) : (
                <ShimmerText>{statuses[current]}</ShimmerText>
              )}
            </Text>
          </Box>
        </m.div>
      </AnimatePresence>
    </Box>
  )
}
