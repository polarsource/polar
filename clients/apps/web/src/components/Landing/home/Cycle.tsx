'use client'

import { Text } from '@polar-sh/orbit'
import { twMerge } from 'tailwind-merge'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'
import { MarginChart } from './MarginChart'
import { useScrollSteps } from './useScrollSteps'

const STEPS = [
  {
    name: 'Sense',
    body: 'Every token and agent run, priced the moment it happens.',
  },
  {
    name: 'Understand',
    body: 'What every customer, plan and model earns you and costs you.',
  },
  {
    name: 'Decide',
    body: 'A new price, tried on real usage before it ships.',
  },
  {
    name: 'Act',
    body: 'The change goes live, within the policy you define.',
  },
]

/** How Polar drives: one chart that the scroll draws, and the four steps that draw it. */
export const Cycle = () => {
  const { runwayRef, cardRef, current, goTo } = useScrollSteps(STEPS.length)

  return (
    <Ground id="how-it-works" ruled={false} className="py-0 md:py-0">
      <div ref={runwayRef} className="h-[320svh]">
        <div
          ref={cardRef}
          className="sticky top-20 flex h-[calc(100svh-6.5rem)] min-h-[30rem] flex-col gap-6 overflow-hidden rounded-lg bg-[#f4f4f4] py-6 md:py-8"
        >
          <div className="px-6 md:px-8">
            <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
              How it works
            </DisplayTitle>
          </div>

          <MarginChart live={current === STEPS.length - 1} />

          <div className="flex flex-col gap-4 px-6 md:px-8">
            <ol className="grid grid-cols-[auto_auto_auto_auto] gap-x-3 md:grid-cols-4">
              {STEPS.map(({ name, body }, index) => (
                <li key={name}>
                  <button
                    type="button"
                    aria-current={index === current ? 'step' : undefined}
                    onClick={() => goTo(index)}
                    className={twMerge(
                      'flex h-full w-full cursor-pointer flex-col gap-1 text-left transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#0a3cff] motion-reduce:transition-none md:pr-6',
                      index === current
                        ? 'text-[#111112]'
                        : 'text-[#8a8b8d] hover:text-[#111112]',
                    )}
                  >
                    <Text variant="body" as="span" color="inherit">
                      {name}
                    </Text>
                    <span className="max-md:sr-only">
                      <Text
                        variant="body"
                        as="span"
                        color="inherit"
                        wrap="pretty"
                      >
                        {body}
                      </Text>
                    </span>
                  </button>
                </li>
              ))}
            </ol>
            <div aria-hidden className="min-h-12 md:hidden">
              <Text variant="body" as="p" color="inherit" wrap="pretty">
                {STEPS[current].body}
              </Text>
            </div>
          </div>
        </div>
      </div>
    </Ground>
  )
}
