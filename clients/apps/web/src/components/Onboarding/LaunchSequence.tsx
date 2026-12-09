'use client'

import { ShimmerText } from '@/components/Shared/ShimmerText'
import { SpinnerNoMargin, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check } from '@polar-sh/orbit/icons'
import { useEffect, useState } from 'react'

// How long each status after the first holds before the next.
const STEP_MS = 1100
// How long the last status holds before the flow moves on.
const DONE_MS = 1400
// How long a status takes to leave before the next arrives.
const LEAVE_MS = 320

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
  const [leaving, setLeaving] = useState(false)
  const finished = current >= statuses.length - 1
  const done = finished && ready

  useEffect(() => {
    if (!ready) return
    if (leaving) {
      const timeout = setTimeout(() => {
        setCurrent((index) => index + 1)
        setLeaving(false)
      }, LEAVE_MS)
      return () => clearTimeout(timeout)
    }
    const timeout = setTimeout(
      () => (finished ? onDone() : setLeaving(true)),
      finished ? DONE_MS : STEP_MS,
    )
    return () => clearTimeout(timeout)
  }, [ready, leaving, finished, current, onDone])

  return (
    <Box
      role="status"
      width="100%"
      justifyContent="center"
      paddingHorizontal="l"
    >
      <StatusLine
        key={statuses[current]}
        status={statuses[current]}
        done={done}
        leaving={leaving}
      />
    </Box>
  )
}

const StatusLine = ({
  status,
  done,
  leaving,
}: {
  status: string
  done: boolean
  leaving: boolean
}) => {
  // Mounts hidden, rises into place, and lifts away when it leaves.
  const [shown, setShown] = useState(false)
  useEffect(() => {
    const frame = requestAnimationFrame(() => setShown(true))
    return () => cancelAnimationFrame(frame)
  }, [])

  return (
    <Box
      alignItems="center"
      columnGap="m"
      opacity={shown && !leaving ? 1 : 0}
      transform={
        leaving
          ? 'translateY(-6px)'
          : shown
            ? 'translateY(0)'
            : 'translateY(6px)'
      }
      transitionProperty="all"
      transitionDuration={leaving ? 'slow' : 'slower'}
      ease={leaving ? 'accelerate' : 'decelerate'}
    >
      <Box
        width={16}
        height={16}
        flexShrink={0}
        alignItems="center"
        justifyContent="center"
        color="text-tertiary"
      >
        {done ? <Check size={14} /> : <SpinnerNoMargin className="size-3.5" />}
      </Box>
      <Text fontSize={3} textWrap="pretty">
        {done ? status : <ShimmerText>{status}</ShimmerText>}
      </Text>
    </Box>
  )
}
