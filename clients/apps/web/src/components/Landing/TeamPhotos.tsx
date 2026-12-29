'use client'

import { StaticImage } from '@/components/Image/StaticImage'
import { useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'

/** Photos from the company page that keep their faces in a wide crop, and clear of the words in the lower left. */
const PHOTOS = ['18', '72', '04', '82', '34', '49', '54', '35']

const HOLD = 900

/** The team, one photo cut to the next, filling the positioned element it is put in. */
export const TeamPhotos = ({ sizes }: { sizes: string }) => {
  const still = useReducedMotion() ?? false
  const [current, setCurrent] = useState(0)

  useEffect(() => {
    if (still) return
    const timer = window.setInterval(
      () => setCurrent((index) => (index + 1) % PHOTOS.length),
      HOLD,
    )
    return () => window.clearInterval(timer)
  }, [still])

  return (
    <span className="absolute inset-0 bg-[#111112]">
      {PHOTOS.map((photo, index) => (
        <StaticImage
          key={photo}
          src={`/assets/landing/company/team/${photo}.jpg`}
          alt=""
          fill
          loading="eager"
          sizes={sizes}
          className="object-cover object-[50%_35%]"
          style={{ opacity: index === current ? 1 : 0 }}
        />
      ))}
      <span className="absolute inset-0 bg-linear-to-t from-black/70 via-black/20 to-transparent" />
    </span>
  )
}
