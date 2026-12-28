'use client'

import { Text } from '@polar-sh/orbit'
import { AnimatePresence, useReducedMotion } from 'motion/react'
import * as m from 'motion/react-m'
import { useEffect, useState } from 'react'
import LogoIcon from '@/components/Brand/logos/LogoIcon'
import { useInView } from '@/hooks/useInView'
import { DisplayTitle } from '../DisplayTitle'

const BEAT = 1800

/** Something that happens in the product, and what Polar does about it. */
const MOMENTS = [
  ['Trial started', 'Access unlocked'],
  ['Trial ended', 'Converted to Pro'],
  ['Agent worked overnight', '1,204 events tracked'],
  ['$18.20 in model costs', 'Captured per event'],
  ['Priced at a 60% margin', 'Charged $45.50'],
  ['48,210 tokens', 'Billed at $0.42'],
  ['Out of credits', 'Topped up'],
  ['Upgraded mid-month', 'Prorated automatically'],
  ['Your Pro plan', 'Costs $14 to serve'],
  ['One line of code', 'Pro is now $39'],
  ['Version 12 published', 'Subscribers keep $29'],
  ['Sale in Berlin', 'VAT collected and filed'],
  ['Card declined', 'Retried and paid'],
  ['$12,480 earned', 'Paid out to your bank'],
]

/** Where it all leads. Stays put while the moments pass. */
const CLOSING = 'Let your business drive itself.'

/** A line that gives way to the next: the old one lifts off as the new one comes up under it. */
const Line = ({ text, delay = 0 }: { text: string; delay?: number }) => (
  <span className="grid justify-items-center">
    <AnimatePresence initial={false}>
      <m.span
        key={text}
        className="col-start-1 row-start-1 whitespace-nowrap"
        initial={{ opacity: 0, y: '0.7em', filter: 'blur(6px)' }}
        animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
        exit={{ opacity: 0, y: '-0.7em', filter: 'blur(6px)' }}
        transition={{ duration: 0.7, delay, ease: [0.3, 0, 0, 1] }}
      >
        {text}
      </m.span>
    </AnimatePresence>
  </span>
)

/** The headline as it happens, one moment at a time. */
export const HeroFigure = () => {
  const { ref, inView } = useInView('0px')
  const still = useReducedMotion() ?? false
  const [beat, setBeat] = useState(0)

  useEffect(() => {
    if (still || !inView) return
    const timer = setInterval(
      () => setBeat((current) => (current + 1) % MOMENTS.length),
      BEAT,
    )
    return () => clearInterval(timer)
  }, [still, inView])

  const [cause, response] = MOMENTS[beat]

  return (
    <div
      ref={ref}
      role="img"
      aria-label={[...MOMENTS.map((moment) => moment.join('. ')), CLOSING].join(
        '. ',
      )}
      className="relative flex h-88 w-full items-center justify-center rounded-lg bg-[#f4f4f4] px-6 text-center text-[#111112] md:h-[33rem]"
    >
      <span className="absolute inset-x-0 top-9 flex justify-center text-[#c8c8c8] md:top-14">
        <LogoIcon size={32} />
      </span>
      <DisplayTitle as="p" size="min(7.2vw, 1.1rem + 2.4vw, 2.75rem)">
        <span className="block pb-[0.3em] text-[#8a8b8d]">
          <Line text={cause} />
        </span>
        <Line text={response} delay={0.12} />
      </DisplayTitle>
      <div className="absolute inset-x-6 bottom-9 text-[#a8a8a8] md:bottom-14">
        <Text variant="body" as="p" color="inherit" wrap="balance">
          {CLOSING}
        </Text>
      </div>
    </div>
  )
}
