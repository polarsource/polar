import { Text } from '@polar-sh/orbit'
import type { ReactNode } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { Flow } from './Flow'
import { Ground } from './ground'

export const STEPS: { name: string; body: string; glyph: ReactNode }[] = [
  {
    name: 'Sense',
    body: 'Your business will feel every event the moment it happens.',
    /** Something coming in from either side. */
    glyph: (
      <>
        <circle cx={60} cy={60} r={32} />
        <path d="M9 60h19M92 60h19M60 46v28" />
      </>
    ),
  },
  {
    name: 'Understand',
    body: 'It will know what each customer earns you and costs you.',
    /** A line drawn through it, and where it is read. */
    glyph: (
      <>
        <circle cx={60} cy={60} r={32} />
        <path d="M9 60h102M60 46v28" />
      </>
    ),
  },
  {
    name: 'Decide',
    body: 'It will try a change on real usage before making it.',
    /** Up or down, weighed in the middle. */
    glyph: (
      <>
        <circle cx={60} cy={60} r={32} />
        <path d="M60 9v19M60 92v19M46 60h28" />
      </>
    ),
  },
  {
    name: 'Act',
    body: 'It will make the change itself, within the policy you define.',
    /** The hand, turned. */
    glyph: (
      <>
        <circle cx={60} cy={60} r={32} />
        <path d="M24 24l13.4 13.4M82.6 82.6l13.4 13.4M50 70l20-20" />
      </>
    ),
  },
]

/** Where Polar is heading: the loop a business will run by itself, as four steps side by side. */
export const Cycle = () => (
  <Ground id="vision">
    <div className="flex flex-col gap-12 md:gap-16">
      <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
        Our Vision{' '}
        <span className="block text-[#8a8b8d]">Where we are heading</span>
      </DisplayTitle>
      <div className="flex flex-col gap-3">
        <Flow />
        <ol className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(({ name, body, glyph }) => (
            <li
              key={name}
              className="relative flex min-h-52 flex-col justify-between gap-6 rounded-lg bg-[#f4f4f4] p-6 md:min-h-[24rem]"
            >
              <span className="relative">
                <Text variant="heading-xxs" as="h3" color="inherit">
                  {name}
                </Text>
              </span>
              <div className="relative flex justify-center">
                <svg
                  aria-hidden
                  viewBox="0 0 120 120"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={1}
                  className="size-30 overflow-visible md:size-40"
                >
                  {glyph}
                </svg>
              </div>
              <div className="relative text-[#111112]/65">
                <Text variant="body" as="p" color="inherit" wrap="pretty">
                  {body}
                </Text>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </div>
  </Ground>
)
