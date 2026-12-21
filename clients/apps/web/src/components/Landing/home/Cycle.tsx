import { Text } from '@polar-sh/orbit'
import type { ReactNode } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'
import { Light } from './Light'

export const STEPS: { name: string; body: string; glyph: ReactNode }[] = [
  {
    name: 'Sense',
    body: 'Your business will feel every event the moment it happens.',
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
    body: 'It will know what each customer earns you and costs you.',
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
    body: 'It will try a change on real usage before making it.',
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
    body: 'It will make the change itself, within the policy you define.',
    /** The dial, turned to its new setting. */
    glyph: (
      <>
        <circle cx={60} cy={60} r={32} />
        <circle cx={92} cy={60} r={5} fill="currentColor" stroke="none" />
      </>
    ),
  },
]

/** Where Polar is heading: the loop a business will run by itself, as four steps side by side. */
export const Cycle = () => (
  <Ground id="vision" ruled={false}>
    <div className="flex flex-col gap-12 md:gap-16">
      <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
        Our Vision{' '}
        <span className="block text-[#8a8b8d]">Where we are heading</span>
      </DisplayTitle>
      <ol className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
        {STEPS.map(({ name, body, glyph }) => (
          <li
            key={name}
            className="relative flex min-h-52 flex-col justify-between gap-6 rounded-lg bg-[#f0f0f0] p-6 md:min-h-[24rem]"
          >
            <Light
              name={`mist-${name.toLowerCase()}`}
              quiet
              sizes="(min-width: 1024px) 25vw, (min-width: 768px) 50vw, 100vw"
            />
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
  </Ground>
)
