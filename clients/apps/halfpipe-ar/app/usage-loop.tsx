'use client'

import { useEffect, useState } from 'react'
import { simulateTick } from './usage-actions'

// Roughly one batch a second, so the meters tick up live
const nextDelay = () => 800 + Math.random() * 400

// Sends a second's worth of usage at a time while running
export function UsageLoop({
  organizationId,
  scheduleId,
}: {
  organizationId: string
  scheduleId: string
}) {
  const [running, setRunning] = useState(false)

  useEffect(() => {
    if (!running) return
    let stopped = false
    let timeout: ReturnType<typeof setTimeout>

    // Each batch waits for the previous one, so requests never pile up
    const tick = async () => {
      try {
        await simulateTick(organizationId, scheduleId)
      } catch {
        setRunning(false)
        return
      }
      if (!stopped) timeout = setTimeout(tick, nextDelay())
    }
    void tick()

    return () => {
      stopped = true
      clearTimeout(timeout)
    }
  }, [running, organizationId, scheduleId])

  return (
    <button
      type="button"
      className={running ? 'small live' : 'secondary small'}
      onClick={() => setRunning((r) => !r)}
    >
      {running ? 'Stop live usage' : 'Start live usage'}
    </button>
  )
}
