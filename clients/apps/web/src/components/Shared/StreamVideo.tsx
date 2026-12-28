'use client'

import { VolumeOff, VolumeUp } from '@polar-sh/orbit/icons'
import { Stream, StreamPlayerApi } from '@cloudflare/stream-react'
import { Box } from '@polar-sh/orbit/Box'
import { useCallback, useEffect, useRef, useState } from 'react'

const IN_VIEW_THRESHOLD = 0.5

export const StreamVideo = ({
  videoId,
  controls = false,
  silent = false,
}: {
  videoId: string
  controls?: boolean
  /** The video has no sound, so the mute toggle is left out. */
  silent?: boolean
}) => {
  const [muted, setMuted] = useState(true)
  const [inView, setInView] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const streamRef = useRef<StreamPlayerApi | undefined>(undefined)

  useEffect(() => {
    const element = containerRef.current
    if (!element) return
    const observer = new IntersectionObserver(
      ([entry]) => setInView(entry.isIntersecting),
      { threshold: IN_VIEW_THRESHOLD },
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const syncPlayback = useCallback(() => {
    const player = streamRef.current
    if (!player) return
    if (inView) {
      player.play()
    } else {
      player.pause()
    }
  }, [inView])

  useEffect(syncPlayback, [syncPlayback])

  return (
    <div ref={containerRef}>
      <Box
        display="block"
        position="relative"
        width="100%"
        overflow="hidden"
        backgroundColor="background-secondary"
      >
        <Stream
          src={videoId}
          streamRef={streamRef}
          controls={controls}
          muted={muted}
          loop
          onCanPlay={syncPlayback}
        />
        {controls || silent ? null : (
          <button
            type="button"
            onClick={() => setMuted((value) => !value)}
            aria-label={muted ? 'Unmute video' : 'Mute video'}
            aria-pressed={!muted}
            className="absolute top-3 right-3 z-10 flex h-10 w-10 cursor-pointer items-center justify-center text-2xl text-white md:top-6 md:right-6 md:text-3xl"
          >
            {muted ? (
              <VolumeOff fontSize="inherit" />
            ) : (
              <VolumeUp fontSize="inherit" />
            )}
          </button>
        )}
      </Box>
    </div>
  )
}
