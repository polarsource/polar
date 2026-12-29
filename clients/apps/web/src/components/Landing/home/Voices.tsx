'use client'

import VercelIcon from '@/components/Icons/VercelIcon'
import { Text } from '@polar-sh/orbit'
import { ArrowUpRight } from '@polar-sh/orbit/icons'
import { useState, type ReactNode } from 'react'
import { twMerge } from 'tailwind-merge'
import { FastAPICloud, StillaAIWordmark } from '../Logos'
import { Ground, PageLink, PROSE } from './ground'
import { Turns, useSeen } from './Turns'

interface Voice {
  name: string
  company: string
  logo: ReactNode
  quote: string
  /** Where it was said. */
  href: string
}

const VOICES: Voice[] = [
  {
    name: 'Guillermo Rauch',
    company: 'Vercel',
    href: 'https://x.com/rauchg/status/1909810055622672851',
    logo: <VercelIcon width={40} height={40} />,
    quote:
      'The speed at which Polar is executing on the financial infrastructure primitives the new world needs is very impressive.',
  },
  {
    name: 'Siavash Ghorbani',
    company: 'Stilla AI',
    href: '/customers/stilla-ai',
    logo: <StillaAIWordmark size={36} />,
    quote:
      'The Python SDK and webhook infrastructure made integration straightforward. We had production-ready billing in hours, not weeks.',
  },
  {
    name: 'Sebastián Ramírez',
    company: 'FastAPI',
    href: 'https://fastapicloud.com',
    logo: <FastAPICloud size={30} />,
    quote:
      'Polar has been giving us the high attention support of a startup, with an enterprise-level product and service.',
  },
]

/** The way to where it was said, stretched over the whole quote. */
const Source = ({ name, href }: { name: string; href: string }) => {
  const className = `flex items-center justify-center gap-1.5 rounded-sm after:absolute after:inset-0 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#0a3cff] ${PROSE}`
  const label = (
    <>
      <Text variant="body" as="span" color="inherit">
        {name}
      </Text>
      <span
        aria-hidden
        className="text-[#8a8b8d] transition-colors group-hover:text-[#111112]"
      >
        <ArrowUpRight size={16} />
      </span>
    </>
  )
  return href.startsWith('/') ? (
    <PageLink href={href} className={className}>
      {label}
    </PageLink>
  ) : (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={className}
    >
      {label}
    </a>
  )
}

/**
 * What people say about Polar, one voice at a time. All of them are laid on top of each other, so the page never moves, and
 * the clock starts the first time the section is seen.
 */
export const Voices = () => {
  const { ref, seen } = useSeen('-20% 0px')
  const [current, setCurrent] = useState(0)

  return (
    <Ground id="voices">
      <div
        ref={ref}
        className="flex flex-col items-center gap-10 rounded-lg bg-[#f4f4f4] px-5 pt-14 pb-10 text-center md:gap-16 md:px-12 md:pt-28 md:pb-16"
      >
        <div className="grid w-full max-w-5xl">
          {VOICES.map(({ name, company, logo, quote, href }, index) => (
            <figure
              key={name}
              inert={index !== current}
              className={twMerge(
                'group relative col-start-1 row-start-1 flex flex-col items-center justify-between gap-10 transition-opacity duration-500 motion-reduce:transition-none md:gap-14',
                index === current ? 'opacity-100 delay-300' : 'opacity-0',
              )}
            >
              <span aria-hidden className="flex h-10 items-center">
                {logo}
              </span>
              <blockquote className="flex grow items-center">
                <p className="font-display text-[clamp(1.625rem,3.4vw,2.75rem)] leading-[1.2] tracking-[-0.015em] text-balance">
                  “{quote}”
                </p>
              </blockquote>
              <figcaption className={`flex flex-col ${PROSE}`}>
                <Source name={name} href={href} />
                <Text variant="body" as="span" color="muted">
                  {company}
                </Text>
              </figcaption>
            </figure>
          ))}
        </div>
        <Turns
          label="Who is speaking"
          names={VOICES.map(({ name }) => name)}
          current={current}
          onTurn={setCurrent}
          seconds={15}
          running={seen}
        />
      </div>
    </Ground>
  )
}
