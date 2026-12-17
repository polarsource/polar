'use client'

import { useEffect, useState } from 'react'
import { SIMULATION_SECONDS } from '../lib/meters'
import { simulateTick } from './usage-actions'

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
      if (!stopped) timeout = setTimeout(tick, SIMULATION_SECONDS * 1000)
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
