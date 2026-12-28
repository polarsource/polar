'use client'

import { Text } from '@polar-sh/orbit'
import { useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { useInView } from '@/hooks/useInView'
import { Marks } from './storyFlowFigures'

const STEPS = [
  {
    name: 'Usage',
    value: '12,400 events',
    detail: ['Sent from your app', 'as it happens'],
  },
  {
    name: 'Metered',
    value: '36.4M tokens',
    detail: ['Counted in real time', 'for every customer'],
  },
  {
    name: 'Invoiced',
    value: '$383.63',
    detail: ['Priced and charged', 'every billing cycle'],
  },
  {
    name: 'Margin',
    value: '68%',
    detail: ['Revenue against', 'what the models cost'],
  },
]

/** A round: the dots hidden, then each step, then everything fading out before the next round. */
const BEATS = [
  { step: 0, hidden: true, ms: 80 },
  { step: 0, hidden: false, ms: 3600 },
  { step: 1, hidden: false, ms: 2800 },
  { step: 2, hidden: false, ms: 2800 },
  { step: 3, hidden: false, ms: 2800 },
  { step: 3, hidden: true, ms: 450 },
]

/** Usage becoming money in one drawing: events, a meter, an invoice and what was kept. */
export const StoryFlow = () => {
  const { ref, inView } = useInView('0px')
  const still = useReducedMotion() ?? false
  const [beat, setBeat] = useState(0)

  useEffect(() => {
    if (still || !inView) return
    const timer = setTimeout(
      () => setBeat((beat + 1) % BEATS.length),
      BEATS[beat].ms,
    )
    return () => clearTimeout(timer)
  }, [still, inView, beat])

  const { step, hidden } = BEATS[still && BEATS[beat].hidden ? 1 : beat]

  return (
    <div
      ref={ref}
      className="flex flex-col gap-10 rounded-lg bg-[#f4f4f4] p-6 text-[#111112] md:gap-14 md:p-12"
    >
      <div
        role="img"
        aria-label="Usage events are metered, invoiced and shown as margin"
        className="relative mx-1 h-56 max-md:mt-4 md:h-64"
      >
        <Marks step={step} hidden={hidden} />
      </div>
      <div className="grid grid-cols-2 gap-x-6 gap-y-8 xl:grid-cols-4">
        {STEPS.map(({ name, value, detail }, index) => (
          <button
            key={name}
            type="button"
            aria-pressed={step === index}
            onClick={() => setBeat(index + 1)}
            className={twMerge(
              'group flex cursor-pointer flex-col gap-4 text-left transition-opacity duration-500 outline-none motion-reduce:transition-none',
              step === index ? 'opacity-100' : 'opacity-40 hover:opacity-70',
            )}
          >
            <span className="relative h-px w-full bg-[#c4c4c4] group-focus-visible:bg-[#0a3cff]">
              {step === index && !hidden && (
                <span
                  className="absolute inset-0 origin-left bg-[#111112] motion-reduce:animate-none!"
                  style={{
                    animation: `bar-grow-x ${BEATS[index + 1].ms}ms linear both`,
                  }}
                />
              )}
            </span>
            <span className="flex flex-col tabular-nums">
              <span className="text-[#6b6c6e]">
                <Text variant="body" as="span" color="inherit">
                  {name}
                </Text>
              </span>
              <Text variant="heading-xxs" as="span" color="inherit">
                {value}
              </Text>
            </span>
            <span className="flex flex-col text-[#6b6c6e]">
              {detail.map((line) => (
                <Text
                  key={line}
                  variant="default"
                  as="span"
                  color="inherit"
                  leading="snug"
                >
                  {line}
                </Text>
              ))}
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}
