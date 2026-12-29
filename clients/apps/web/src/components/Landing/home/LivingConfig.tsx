'use client'

import { Text } from '@polar-sh/orbit'
import { useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { useInView } from '@/hooks/useInView'

/** A config file as `@polar-sh/config` takes it, from its meters on. */
const FILE = [
  'meters: ({ meter, events }) => ({',
  "  ai_tokens: meter('AI tokens')",
  '    .on(events.completion)',
  "    .sum('_llm.total_tokens'),",
  '}),',
  'benefits: ({ credits }) => ({',
  "  tokens: credits('Monthly tokens')",
  "    .meter('ai_tokens')",
  '    .units(100_000),',
  '}),',
  'products: ({ product, fixed }) => ({',
  "  pro: product('Pro')",
  '    .prices(fixed().amount(usd(29)))',
  "    .recurring('monthly')",
  "    .trial(7, 'days')",
  "    .grants(['tokens']),",
  '}),',
]

interface Edit {
  line: number
  from: string
  to: string
  /** What it means for whoever buys next, and for everyone who already has. */
  next: string
  kept: string
}

const EDITS: Edit[] = [
  {
    line: 12,
    from: '29',
    to: '39',
    next: 'New customers pay $39',
    kept: 'Everyone else keeps $29',
  },
  {
    line: 14,
    from: '7',
    to: '14',
    next: 'New customers try it for 14 days',
    kept: 'Running trials stay as they are',
  },
  {
    line: 8,
    from: '100_000',
    to: '250_000',
    next: 'New customers get 250k tokens',
    kept: 'Everyone else keeps 100k',
  },
]

const LAST = EDITS.length - 1

/** How dark a line is, by how far it is from the one in focus. */
const SHADES = [1, 0.4, 0.26, 0.13]

const ARRIVE = 1500
const KEY = 85
const READ = 3400

const strokes = ({ from, to }: Edit) => from.length + to.length

/** The value part of the way through being deleted and typed over. */
const typedOver = ({ from, to }: Edit, typed: number) =>
  typed <= from.length
    ? from.slice(0, from.length - typed)
    : to.slice(0, typed - from.length)

/** What a line that is not in focus says. An edit stands until its line has faded out of sight, so nobody sees it taken back. */
const valueAt = (index: number, current: number, typed: number) => {
  const { from, to } = EDITS[index]
  const stands =
    typed === 0
      ? index < current || (current === 0 && index === LAST)
      : index < current && current !== LAST
  return stands ? to : from
}

const useEdits = () => {
  const { ref, inView } = useInView('-20% 0px')
  const still = useReducedMotion() ?? false
  const [{ current, typed }, setPlace] = useState({ current: 0, typed: 0 })
  const end = strokes(EDITS[current])

  useEffect(() => {
    if (still || !inView) return
    const isDone = typed === end
    const timer = window.setTimeout(
      () =>
        setPlace(
          isDone
            ? { current: (current + 1) % EDITS.length, typed: 0 }
            : { current, typed: typed + 1 },
        ),
      isDone ? READ : typed === 0 ? ARRIVE : KEY,
    )
    return () => window.clearTimeout(timer)
  }, [still, inView, current, typed, end])

  return { ref, current, typed: still ? end : typed }
}

/** A step up from the page's running text, growing with the code beside it. */
const OUTCOME =
  '[&>span]:text-[1.25rem]! [&>span]:leading-[1.35]! lg:[&>span]:text-[clamp(1.125rem,1.75vw,1.5rem)]!'

const Outcome = ({ edit: { next, kept } }: { edit: Edit }) => (
  <span className={`flex flex-col ${OUTCOME}`}>
    <Text variant="heading-xxs" as="span" color="inherit">
      {next}
    </Text>
    <span className={`text-[#8a8b8d] ${OUTCOME}`}>
      <Text variant="heading-xxs" as="span" color="inherit">
        {kept}
      </Text>
    </span>
  </span>
)

const EASE = 'ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none'

/** The catalog as a file passing through a lens: a line comes into focus, a value is typed over, and what that changes is drawn out beside it. */
export const LivingConfig = () => {
  const { ref, current, typed } = useEdits()
  const focus = EDITS[current].line
  const isDone = typed === strokes(EDITS[current])

  return (
    <div
      ref={ref}
      role="img"
      aria-label={EDITS.map(({ next, kept }) => `${next}. ${kept}.`).join(' ')}
      className="rounded-lg bg-[#f4f4f4] px-5 py-6 md:px-12 md:py-14"
    >
      <div className="relative h-[14em] overflow-hidden text-[clamp(0.8125rem,2.1vw,1.75rem)]">
        <div
          className={`absolute inset-x-0 top-1/2 transition-transform duration-1000 ${EASE}`}
          style={{ transform: `translateY(${-(focus + 0.5) * 2}em)` }}
        >
          {FILE.map((line, number) => {
            const index = EDITS.findIndex((edit) => edit.line === number)
            const edit = EDITS[index]
            const inFocus = number === focus
            const [before, after] = edit ? line.split(edit.from) : [line, '']
            return (
              <div
                key={number}
                className={`flex h-[2em] items-center gap-[1.2em] transition-opacity duration-1000 ${EASE}`}
                style={{ opacity: SHADES[Math.abs(number - focus)] ?? 0 }}
              >
                <span className="shrink-0 font-mono tracking-[-0.02em] whitespace-pre">
                  {before}
                  {edit ? (
                    <span
                      className={twMerge(
                        'transition-colors duration-500',
                        inFocus && 'text-[#0a3cff]',
                      )}
                    >
                      {inFocus
                        ? typedOver(edit, typed)
                        : valueAt(index, current, typed)}
                      <span
                        className={twMerge(
                          '-mr-[2px] inline-block h-[1.15em] w-[2px] translate-y-[0.2em] bg-[#0a3cff] transition-opacity duration-300',
                          inFocus && !isDone ? 'opacity-100' : 'opacity-0',
                        )}
                      />
                    </span>
                  ) : null}
                  {after}
                </span>
                {edit ? (
                  <>
                    <span
                      className={twMerge(
                        'h-px grow origin-left bg-[#111112] transition-transform duration-700 max-lg:hidden',
                        EASE,
                        inFocus && isDone ? 'scale-x-100' : 'scale-x-0',
                      )}
                    />
                    <span
                      className={twMerge(
                        'w-[clamp(16.5rem,25.5vw,22rem)] shrink-0 transition-[opacity,translate] duration-700 max-lg:hidden',
                        EASE,
                        inFocus && isDone
                          ? 'translate-x-0 opacity-100 delay-300'
                          : '-translate-x-2 opacity-0',
                      )}
                    >
                      <Outcome edit={edit} />
                    </span>
                  </>
                ) : null}
              </div>
            )
          })}
        </div>
      </div>
      <div className="mt-4 grid border-t border-[#e0e0e0] pt-5 lg:hidden">
        {EDITS.map((edit, index) => (
          <span
            key={edit.line}
            className={twMerge(
              'col-start-1 row-start-1 transition-opacity duration-500 motion-reduce:transition-none',
              index === current && isDone ? 'opacity-100' : 'opacity-0',
            )}
          >
            <Outcome edit={edit} />
          </span>
        ))}
      </div>
    </div>
  )
}
