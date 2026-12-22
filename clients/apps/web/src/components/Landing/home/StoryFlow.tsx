'use client'

import { Text } from '@polar-sh/orbit'
import { useReducedMotion } from 'motion/react'
import { type ReactNode, useEffect, useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { useInView } from '@/hooks/useInView'
import { Bars, Events, Charge, Gap } from './storyFlowFigures'

const STEPS: {
  name: string
  value: string
  lines: [string, string][]
  figure: (on: boolean) => ReactNode
}[] = [
  {
    name: 'Usage',
    value: '12,400 events',
    lines: [
      ['llm.completion', '1,840 tokens'],
      ['agent.run', '12,400 tokens'],
    ],
    figure: (on) => <Events on={on} />,
  },
  {
    name: 'Metered',
    value: '36.4M tokens',
    lines: [
      ['Input', '21.9M'],
      ['Output', '14.5M'],
    ],
    figure: (on) => <Bars on={on} />,
  },
  {
    name: 'Invoiced',
    value: '$383.63',
    lines: [
      ['Pro', '$20.00'],
      ['Usage', '$363.63'],
    ],
    figure: (on) => <Charge on={on} />,
  },
  {
    name: 'Margin',
    value: '68%',
    lines: [
      ['Revenue', '$383.63'],
      ['Model cost', '$121.40'],
    ],
    figure: (on) => <Gap on={on} share={68} />,
  },
]

const STEP_MS = 2400
/** A short blank beat, every step, then a pause with all of them done before it starts again. */
const BLANK_MS = 500
const TICKS = STEPS.length + 3

/** Usage becoming money, one step after another: events, a meter, an invoice and what was kept. */
export const StoryFlow = () => {
  const { ref, inView } = useInView('0px')
  const still = useReducedMotion() ?? false
  const [tick, setTick] = useState(0)

  useEffect(() => {
    if (still || !inView) return
    const timer = setTimeout(
      () => setTick((tick + 1) % TICKS),
      tick === 0 ? BLANK_MS : STEP_MS,
    )
    return () => clearTimeout(timer)
  }, [still, inView, tick])

  const step = still ? STEPS.length : tick - 1

  return (
    <div
      ref={ref}
      role="img"
      aria-label="Usage events are metered, invoiced and shown as margin"
      className="grid gap-3 text-[#111112] sm:grid-cols-2 xl:grid-cols-4"
    >
      {STEPS.map(({ name, value, lines, figure }, index) => {
        const on = step >= index
        return (
          <div
            key={name}
            className="flex flex-col gap-8 rounded-lg bg-[#f4f4f4] p-6"
          >
            <span className="relative h-24">{figure(on)}</span>
            <div
              className={twMerge(
                'flex flex-col gap-4 whitespace-nowrap tabular-nums transition-opacity duration-500 motion-reduce:transition-none',
                on ? 'opacity-100' : 'opacity-30',
              )}
            >
              <span className="flex flex-col">
                <span className="text-[#8a8b8d]">
                  <Text variant="body" as="span" color="inherit">
                    {name}
                  </Text>
                </span>
                <Text variant="heading-xxs" as="span" color="inherit">
                  {value}
                </Text>
              </span>
              <span className="flex flex-col text-[#6b6c6e]">
                {lines.map(([label, amount]) => (
                  <span
                    key={label}
                    className="flex justify-between gap-4 border-t border-[#e4e4e4] py-2"
                  >
                    <Text variant="default" as="span" color="inherit">
                      {label}
                    </Text>
                    <Text variant="default" as="span" color="inherit">
                      {amount}
                    </Text>
                  </span>
                ))}
              </span>
            </div>
          </div>
        )
      })}
    </div>
  )
}
