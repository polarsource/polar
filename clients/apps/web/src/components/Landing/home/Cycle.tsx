import { Text } from '@polar-sh/orbit'
import type { ReactNode } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'

const STEPS: { name: string; body: string; glyph: ReactNode }[] = [
  {
    name: 'Sense',
    body: 'Every token and agent run, priced the moment it happens.',
    /** A signal, picked up. */
    glyph: (
      <>
        <circle cx={60} cy={60} r={32} />
        <circle cx={60} cy={60} r={12} />
      </>
    ),
  },
  {
    name: 'Understand',
    body: 'What every customer, plan and model earns you and costs you.',
    /** One whole, split into what it earns and what it costs. */
    glyph: (
      <>
        <circle cx={60} cy={60} r={32} />
        <path d="M14 72h92" />
      </>
    ),
  },
  {
    name: 'Decide',
    body: 'A new price, tried on real usage before it ships.',
    /** What is, beside what could be. */
    glyph: (
      <>
        <circle cx={46} cy={60} r={32} />
        <circle cx={74} cy={60} r={32} strokeDasharray="3 5" />
      </>
    ),
  },
  {
    name: 'Act',
    body: 'The change goes live, within the policy you define.',
    /** The same two, both real now. */
    glyph: (
      <>
        <circle cx={46} cy={60} r={32} />
        <circle cx={74} cy={60} r={32} />
        <path d="M74 60h46" />
      </>
    ),
  },
]

/** How Polar drives, as four steps side by side. */
export const Cycle = () => (
  <Ground id="how-it-works" ruled={false}>
    <div className="flex flex-col gap-12 md:gap-16">
      <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
        How it works
      </DisplayTitle>
      <ol className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
        {STEPS.map(({ name, body, glyph }) => (
          <li
            key={name}
            className="flex min-h-52 flex-col justify-between gap-6 rounded-lg bg-[#f4f4f4] p-6 md:min-h-[24rem]"
          >
            <Text variant="heading-xxs" as="h3" color="inherit">
              {name}
            </Text>
            <div className="flex justify-center">
              <svg
                aria-hidden
                viewBox="0 0 120 120"
                fill="none"
                stroke="currentColor"
                strokeWidth={1.25}
                className="size-30 overflow-visible md:size-40"
              >
                {glyph}
              </svg>
            </div>
            <div className="text-[#6b6c6e] md:min-h-[4.5rem]">
              <Text variant="body" as="p" color="inherit" wrap="pretty">
                {body}
              </Text>
            </div>
          </li>
        ))}
      </ol>
    </div>
  </Ground>
)
