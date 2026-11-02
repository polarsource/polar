'use client'

import { useEffect, useRef, useState } from 'react'

const DURATION = 700

const easeOut = (t: number) => 1 - (1 - t) ** 3

// Tallies up from the previous value to the new one instead of jumping
export function Counter({
  value,
  decimals = 0,
  currency = false,
}: {
  value: number
  decimals?: number
  currency?: boolean
}) {
  const [shown, setShown] = useState(value)
  const from = useRef(value)

  useEffect(() => {
    const start = from.current
    if (start === value) return
    const startedAt = performance.now()
    let frame = requestAnimationFrame(function step(now) {
      const t = Math.min((now - startedAt) / DURATION, 1)
      const current = start + (value - start) * easeOut(t)
      from.current = current
      setShown(current)
      if (t < 1) frame = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(frame)
  }, [value])

  return new Intl.NumberFormat('en-US', {
    ...(currency ? { style: 'currency', currency: 'usd' } : {}),
    minimumFractionDigits: currency ? decimals : 0,
    maximumFractionDigits: decimals,
  }).format(currency ? shown / 100 : shown)
}
