'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { useRef } from 'react'
import { useScrollShift } from './useScrollShift'

const BASE = '/assets/landing/hero'

/** How far each layer moves per pixel scrolled: the one behind lags, the one in front runs ahead. */
const LIST_DRIFT = 0.07
const DETAIL_DRIFT = -0.08

const Panel = ({
  src,
  alt,
  aspect,
  glint = false,
  priority = false,
}: {
  src: string
  alt: string
  aspect: string
  glint?: boolean
  priority?: boolean
}) => (
  <div className="dark:bg-polar-800 relative overflow-hidden rounded-md bg-gray-200 p-px md:rounded-xl">
    {glint ? (
      <div className="pointer-events-none absolute top-1/2 left-1/2 aspect-square w-[150%] -translate-x-1/2 -translate-y-1/2 [animation:glint_16s_linear_infinite] bg-[conic-gradient(from_-82deg,transparent_0deg,transparent_338deg,rgba(255,255,255,0.28)_352deg,transparent_360deg)] motion-reduce:hidden" />
    ) : null}
    <div
      className="dark:bg-polar-950 relative overflow-hidden rounded-[5px] bg-white md:rounded-[11px]"
      style={{ aspectRatio: aspect }}
    >
      <StaticImage
        src={src}
        alt={alt}
        fill
        sizes="(min-width: 768px) 720px, 75vw"
        className="object-cover"
        priority={priority}
        unoptimized
      />
      {/* A faint glare across the top left corner, as if the panel were glass. */}
      <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(125deg,rgba(255,255,255,0.03)_0%,rgba(255,255,255,0.01)_30%,transparent_30.15%)]" />
    </div>
  </div>
)

/**
 * The dashboard taken apart into its three panels and stacked: the list of meters at the back, the meter over it, and
 * the meter's details in front on the right. The back and front ones drift a little against the middle as the page scrolls.
 */
export const HeroPanels = () => {
  const stage = useRef<HTMLDivElement>(null)

  useScrollShift(stage)

  return (
    <div className="relative aspect-8/5 w-full overflow-y-clip md:aspect-[80/42]">
      <div
        ref={stage}
        className="absolute inset-x-0 top-0 aspect-4/3 md:aspect-video"
      >
        <div
          className="absolute top-[11%] left-0 w-[24%] brightness-75 will-change-transform md:left-0 md:w-[21.3%]"
          style={{ translate: `0 calc(var(--shift, 0px) * ${LIST_DRIFT})` }}
        >
          <Panel
            src={`${BASE}/agent-runs-list-2.webp`}
            alt=""
            aspect="640 / 1679"
          />
        </div>
        <div className="absolute top-[4%] left-[10%] w-[70%] shadow-2xl shadow-black/60 md:left-[15.4%] md:w-[66.3%]">
          <Panel
            src={`${BASE}/agent-runs-meter-2.webp`}
            alt="The Agent Runs meter in the Polar dashboard: its usage chart and its top customers with what each consumed, was credited and owes in overage"
            aspect="1856 / 1679"
            glint
            priority
          />
        </div>
        <div
          className="absolute top-[9%] left-[78%] w-[22%] shadow-2xl shadow-black/60 will-change-transform md:left-[79.9%] md:w-[20.1%]"
          style={{ translate: `0 calc(var(--shift, 0px) * ${DETAIL_DRIFT})` }}
        >
          <Panel
            src={`${BASE}/agent-runs-details-2.webp`}
            alt=""
            aspect="592 / 1679"
          />
        </div>
      </div>
      {/* The stage is cut short and the panels sink into the page at its foot. */}
      <div className="dark:from-polar-950 pointer-events-none absolute inset-x-0 -bottom-px h-3/5 bg-linear-to-t from-white to-transparent" />
    </div>
  )
}
