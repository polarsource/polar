'use client'

import { Text } from '@polar-sh/orbit'
import { useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { useInView } from '@/hooks/useInView'
import { highlight } from './highlight'
import { COLOR } from './SetupGuide'

const CHECK = `const customer = polar.actor({
  external_customer_id: 'user_123',
})

const usage = await customer.meter({
  external_meter_id: 'ai_tokens',
})

if (!usage || usage.balance <= 0) {
  // Block, downgrade or top up
}

await customer.track({
  name: 'ai_usage',
  metadata: { total_tokens: 1200 },
})`

const FULL = 1000
const MARKS = 40

/** A round: a top-up, the balance drawn down run by run, and a run refused at zero. */
const BEATS = [
  { balance: 1000, event: 'Top-up', change: '+1,000', refused: false },
  { balance: 750, event: 'agent.run', change: '−250', refused: false },
  { balance: 500, event: 'agent.run', change: '−250', refused: false },
  { balance: 250, event: 'agent.run', change: '−250', refused: false },
  { balance: 0, event: 'agent.run', change: '−250', refused: false },
  { balance: 0, event: 'agent.run', change: 'Blocked', refused: true },
]

/** The beat shown when nothing moves: part of the balance used, the rest left. */
const STILL = 3

/** The check as it is written, beside a balance it is guarding. */
export const LimitsFigure = () => {
  const { ref, inView } = useInView('0px')
  const still = useReducedMotion() ?? false
  const [beat, setBeat] = useState(0)

  useEffect(() => {
    if (still || !inView) return
    const timer = setTimeout(() => setBeat((beat + 1) % BEATS.length), 1500)
    return () => clearTimeout(timer)
  }, [still, inView, beat])

  const { balance, event, change, refused } = BEATS[still ? STILL : beat]
  const left = Math.round((balance / FULL) * MARKS)

  return (
    <div
      ref={ref}
      className="grid gap-3 rounded-lg bg-[#f4f4f4] p-3 lg:grid-cols-[3fr_2fr]"
    >
      <div className="min-w-0 overflow-x-auto rounded-md bg-white p-6 md:p-8">
        {CHECK.split('\n').map((line, index) => (
          <div key={index} className="whitespace-pre">
            {line ? (
              highlight(line, 'ts').map(([kind, text], at) => (
                <span key={at} className={COLOR[kind]}>
                  <Text variant="default" as="span" color="inherit" monospace>
                    {text}
                  </Text>
                </span>
              ))
            ) : (
              <br />
            )}
          </div>
        ))}
      </div>
      <div
        aria-hidden
        className="flex min-h-64 flex-col justify-between gap-10 p-3 md:p-5"
      >
        <div className="flex flex-col gap-1">
          <span className="text-[#6b6c6e]">
            <Text variant="body" as="span" color="inherit">
              Balance
            </Text>
          </span>
          <Text variant="heading-xxs" as="span" color="inherit">
            {balance.toLocaleString('en-US')} credits
          </Text>
        </div>
        <div className="flex h-16 items-end justify-between">
          {Array.from({ length: MARKS }, (_, index) => (
            <span
              key={index}
              className={twMerge(
                'w-px transition-[height,background-color] duration-500 motion-reduce:transition-none',
                index < left ? 'h-full bg-[#111112]' : 'h-1 bg-[#a8a8a8]',
              )}
            />
          ))}
        </div>
        <div
          key={still ? STILL : beat}
          className="flex animate-[appear_400ms_ease-out_both] items-baseline justify-between gap-6 border-t border-[#d4d4d4] pt-4 motion-reduce:animate-none"
        >
          <Text variant="body" as="span" color="inherit">
            {event}
          </Text>
          <span className={refused ? 'text-[#111112]' : 'text-[#6b6c6e]'}>
            <Text variant="body" as="span" color="inherit">
              {change}
            </Text>
          </span>
        </div>
      </div>
    </div>
  )
}
