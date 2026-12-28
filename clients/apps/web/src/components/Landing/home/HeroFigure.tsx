'use client'

import { Text } from '@polar-sh/orbit'
import { ChevronRight } from '@polar-sh/orbit/icons'
import { AnimatePresence, useReducedMotion } from 'motion/react'
import * as m from 'motion/react-m'
import { useEffect, useState } from 'react'
import LogoIcon from '@/components/Brand/logos/LogoIcon'
import { useInView } from '@/hooks/useInView'
import { DisplayTitle } from '../DisplayTitle'
import { PageLink } from './ground'

const BEAT = 1800
/** The pause before the first moment, while the card settles. */
const LEAD = 400

/** Something that happens in the product, and what Polar does about it. */
const MOMENTS = [
  ['A new customer paid', 'It was an AI agent'],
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
const CLOSING = 'Let your business drive itself'

/** How far the second line trails the first: enough to feel led, too little to read as late. */
const TRAIL = 0.045

const PAIR = {
  below: {},
  here: { transition: { delayChildren: 0.16, staggerChildren: TRAIL } },
  gone: { transition: { staggerChildren: TRAIL } },
}

const LINE = {
  below: { opacity: 0, y: '0.55em', filter: 'blur(5px)' },
  here: {
    opacity: 1,
    y: 0,
    filter: 'blur(0px)',
    transition: { duration: 0.8, ease: [0.22, 1, 0.36, 1] as const },
  },
  gone: {
    opacity: 0,
    y: '-0.4em',
    filter: 'blur(5px)',
    transition: { duration: 0.32, ease: [0.5, 0, 0.75, 0.4] as const },
  },
}

/** Both lines of a moment as one body: they lift off together, and the next pair settles into the space they left. */
const Moment = ({ moment }: { moment?: string[] }) => (
  <span className="grid justify-items-center">
    <AnimatePresence initial={false}>
      {moment ? (
        <m.span
          key={moment[0]}
          className="col-start-1 row-start-1 whitespace-nowrap"
          variants={PAIR}
          initial="below"
          animate="here"
          exit="gone"
        >
          <m.span
            variants={LINE}
            className="block pb-[0.12em] text-[#8a8b8d] will-change-transform"
          >
            {moment[0]}
          </m.span>
          <m.span variants={LINE} className="block will-change-transform">
            {moment[1]}
          </m.span>
        </m.span>
      ) : null}
    </AnimatePresence>
  </span>
)

/** The headline as it happens, one moment at a time. */
export const HeroFigure = () => {
  const { ref, inView } = useInView('0px')
  const still = useReducedMotion() ?? false
  /** Nothing until the page is live, so the first moment arrives and stays just as the others do. */
  const [beat, setBeat] = useState(-1)

  useEffect(() => {
    if (still || !inView) return
    const timer = setTimeout(
      () => setBeat((beat + 1) % MOMENTS.length),
      beat < 0 ? LEAD : BEAT,
    )
    return () => clearTimeout(timer)
  }, [still, inView, beat])

  return (
    <div
      ref={ref}
      className="relative h-88 w-full rounded-lg bg-[#f4f4f4] text-center text-[#111112] md:h-[33rem]"
    >
      <div
        role="img"
        aria-label={MOMENTS.map((moment) => moment.join('. ')).join('. ')}
        className="flex size-full items-center justify-center px-3"
      >
        <span className="absolute inset-x-0 top-9 flex justify-center text-[#c8c8c8] md:top-14">
          <LogoIcon size={32} />
        </span>
        <DisplayTitle as="p" size="min(7.8vw, 1rem + 3.6vw, 4.25rem)">
          <Moment moment={MOMENTS[still ? 0 : beat]} />
        </DisplayTitle>
      </div>
      <div className="absolute inset-x-3 bottom-9 flex justify-center md:bottom-14">
        <PageLink
          href="/polestar"
          className="inline-flex items-center gap-1 rounded-sm text-[#a8a8a8] outline-offset-4 transition-colors hover:text-[#111112] focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
        >
          <Text variant="heading-xxs" as="span" color="inherit">
            {CLOSING}
          </Text>
          <ChevronRight size={18} />
        </PageLink>
      </div>
    </div>
  )
}
