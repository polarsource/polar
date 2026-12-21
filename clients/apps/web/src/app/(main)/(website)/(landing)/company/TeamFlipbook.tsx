'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { Box } from '@polar-sh/orbit/Box'
import { useEffect, useRef, useState } from 'react'

const FRAME_COUNT = 82
const FLIP_INTERVAL_MS = 350
const LOOKAHEAD = 4
const SEAM_GAP = 12

const FRAMES = Array.from({ length: FRAME_COUNT }, (_, i) =>
  String(i + 1).padStart(2, '0'),
)

// Every round shows each frame exactly once. The frames that closed the
// previous round are kept out of the opening slots, so a repeat is always
// at least SEAM_GAP frames away.
const shuffle = (recent: number[] = []) => {
  const order = FRAMES.map((_, i) => i)
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[order[i], order[j]] = [order[j], order[i]]
  }
  const blocked = new Set(recent)
  const opening = order.filter((i) => !blocked.has(i)).slice(0, SEAM_GAP)
  const opened = new Set(opening)
  return [...opening, ...order.filter((i) => !opened.has(i))]
}

interface Playback {
  queue: number[]
  position: number
}

const advance = ({ queue, position }: Playback): Playback => {
  let nextQueue = queue
  let nextPosition = position + 1
  if (nextQueue.length - nextPosition <= LOOKAHEAD) {
    nextQueue = nextQueue.concat(shuffle(nextQueue.slice(-SEAM_GAP)))
  }
  if (nextPosition >= FRAME_COUNT) {
    nextQueue = nextQueue.slice(FRAME_COUNT)
    nextPosition -= FRAME_COUNT
  }
  return { queue: nextQueue, position: nextPosition }
}

export function TeamFlipbook() {
  const [{ queue, position }, setPlayback] = useState<Playback>(() => ({
    queue: shuffle(),
    position: 0,
  }))
  const [isActive, setIsActive] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
    let inView = false

    const update = () => {
      setIsActive(inView && !document.hidden && !reducedMotion.matches)
    }

    const observer = new IntersectionObserver(
      ([entry]) => {
        inView = entry.isIntersecting
        update()
      },
      { threshold: 0.25 },
    )
    observer.observe(container)
    document.addEventListener('visibilitychange', update)
    reducedMotion.addEventListener('change', update)

    return () => {
      observer.disconnect()
      document.removeEventListener('visibilitychange', update)
      reducedMotion.removeEventListener('change', update)
    }
  }, [])

  useEffect(() => {
    if (!isActive) return
    const id = window.setInterval(() => {
      setPlayback(advance)
    }, FLIP_INTERVAL_MS)
    return () => window.clearInterval(id)
  }, [isActive])

  const current = queue[position]
  const visible = queue.slice(position, position + LOOKAHEAD + 1)

  return (
    <div ref={containerRef} className="absolute inset-0 bg-black">
      <Box position="relative" overflow="hidden" height="100%">
        {visible.map((frame, i) => (
          <StaticImage
            key={frame}
            src={`/assets/landing/company/team/${FRAMES[frame]}.jpg`}
            alt=""
            fill
            loading={i === 0 ? 'eager' : 'lazy'}
            className="object-cover"
            style={{ opacity: frame === current ? 1 : 0 }}
            sizes="(min-width: 1280px) 1280px, 100vw"
          />
        ))}
      </Box>
    </div>
  )
}
