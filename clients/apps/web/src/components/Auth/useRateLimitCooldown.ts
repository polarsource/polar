'use client'

import { useEffect, useState } from 'react'

const FALLBACK_RETRY_AFTER_SECONDS = 15 * 60

const parseRetryAfter = (response: Response): number => {
  const seconds = Number.parseInt(response.headers.get('Retry-After') ?? '', 10)
  return Number.isFinite(seconds) && seconds > 0
    ? seconds
    : FALLBACK_RETRY_AFTER_SECONDS
}

export const useRateLimitCooldown = () => {
  const [endsAt, setEndsAt] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (endsAt === null) return
    const interval = setInterval(() => {
      const current = Date.now()
      setNow(current)
      if (current >= endsAt) setEndsAt(null)
    }, 1000)
    return () => clearInterval(interval)
  }, [endsAt])

  const start = (response: Response) => {
    const current = Date.now()
    setNow(current)
    setEndsAt(current + parseRetryAfter(response) * 1000)
  }

  const secondsLeft =
    endsAt === null ? 0 : Math.max(0, Math.ceil((endsAt - now) / 1000))

  return { isRateLimited: secondsLeft > 0, secondsLeft, start }
}
