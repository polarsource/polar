import type { PropsWithChildren, ReactNode } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { PillLink } from './ground'

/** What shows until the backdrop has loaded. */
const GROUND = {
  ink: 'bg-[#111112]',
  gray: 'bg-[#b9b9b9]',
}

const TONE = {
  dark: 'text-white',
  light: 'text-[#111112]',
}

interface ShowcaseProps {
  title?: string
  /** The large lines at the foot. Wrap a line in a span to dim it. */
  statement: ReactNode
  link?: { href: string; label: string }
  /** Dark for a backdrop that takes white type, light for one that takes ink. */
  tone: keyof typeof TONE
  /** A soft gradient rising from the foot, darker under white type and lighter under ink, for a backdrop with detail under the type. */
  fade?: boolean
  ground?: keyof typeof GROUND
}

/** A wide card over a backdrop: what it is at the top, what it says at the foot, and the way to more. The backdrop is its children. */
export const Showcase = ({
  title,
  statement,
  link,
  tone,
  fade = false,
  ground = 'ink',
  children,
}: PropsWithChildren<ShowcaseProps>) => (
  <div
    className={`relative flex min-h-[36rem] w-full flex-col justify-between gap-64 overflow-hidden rounded-lg p-8 text-left md:min-h-[48rem] md:p-14 ${TONE[tone]} ${GROUND[ground]}`}
  >
    {children}
    {fade ? (
      <span
        aria-hidden
        className={`absolute inset-x-0 bottom-0 h-1/2 bg-linear-to-t to-transparent ${tone === 'dark' ? 'from-[#a6a6a6]/85' : 'from-[#e6e6e6]/90'}`}
      />
    ) : null}
    <div className="relative">
      {title ? (
        <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
          {title}
        </DisplayTitle>
      ) : null}
    </div>
    <div className="relative flex flex-col items-start gap-8 md:flex-row md:items-end md:justify-between">
      <div className="max-w-[17em] text-[clamp(1.75rem,3.4vw,3rem)] [&_span]:block [&_span]:leading-[1.15] [&_span_span]:opacity-60">
        <DisplayTitle as="p" size="1em">
          {statement}
        </DisplayTitle>
      </div>
      {link ? <PillLink href={link.href} label={link.label} /> : null}
    </div>
  </div>
)
