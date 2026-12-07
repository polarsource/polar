'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { useEffect, useRef } from 'react'

const BASE = '/assets/landing/hero'

/** How far down the page the layers keep drifting, and how far each back layer moves per pixel scrolled. */
const REACH = 1200
const LIST_DRIFT = 0.04
const DETAIL_DRIFT = -0.05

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
      <div className="pointer-events-none absolute top-1/2 left-1/2 aspect-square w-[150%] -translate-x-1/2 -translate-y-1/2 [animation:glint_16s_linear_infinite] bg-[conic-gradient(from_0deg,transparent_0deg,transparent_338deg,rgba(255,255,255,0.45)_352deg,transparent_360deg)] motion-reduce:hidden" />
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
    </div>
  </div>
)

/**
 * The dashboard taken apart into its three panels and stacked: the list of meters at the back, the meter over it, and
 * the meter's details in front on the right. The back and front ones drift a little against the middle as the page scrolls.
 */
export const HeroPanels = () => {
  const stage = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = stage.current
    if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches)
      return
    let frame = 0
    const update = () => {
      frame = 0
      const shift = Math.min(Math.max(window.scrollY, 0), REACH)
      el.style.setProperty('--shift', `${shift}px`)
    }
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    update()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      cancelAnimationFrame(frame)
    }
  }, [])

  return (
    <div ref={stage} className="relative aspect-4/3 w-full md:aspect-video">
      <div
        className="absolute top-[11%] left-0 w-[24%] [animation:appear_2s_ease-out_500ms_both] brightness-75 will-change-transform motion-reduce:[animation:none] md:left-[7%] md:w-[18%]"
        style={{ translate: `0 calc(var(--shift, 0px) * ${LIST_DRIFT})` }}
      >
        <Panel src={`${BASE}/panel-list.webp`} alt="" aspect="640 / 1679" />
      </div>
      <div className="absolute top-[4%] left-[10%] w-[70%] [animation:appear_2s_ease-out_800ms_both] shadow-2xl shadow-black/60 motion-reduce:[animation:none] md:left-[20%] md:w-[56%]">
        <Panel
          src={`${BASE}/panel-meter.webp`}
          alt="The Bandwidth meter in the Polar dashboard: its usage chart and its top customers with what each consumed, was credited and owes in overage"
          aspect="1856 / 1679"
          glint
          priority
        />
      </div>
      <div
        className="absolute top-[9%] left-[78%] w-[22%] [animation:appear_2s_ease-out_1100ms_both] shadow-2xl shadow-black/60 will-change-transform motion-reduce:[animation:none] md:left-[74.5%] md:w-[17%]"
        style={{ translate: `0 calc(var(--shift, 0px) * ${DETAIL_DRIFT})` }}
      >
        <Panel src={`${BASE}/panel-details.webp`} alt="" aspect="592 / 1679" />
      </div>
    </div>
  )
}
