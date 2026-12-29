'use client'

import { useInView } from '@/hooks/useInView'
import { useState } from 'react'
import { twMerge } from 'tailwind-merge'

/** Whether an element has been on screen yet. Once it has, it stays so. */
export const useSeen = (margin: string) => {
  const { ref, inView } = useInView(margin)
  const [seen, setSeen] = useState(false)

  if (inView && !seen) setSeen(true)

  return { ref, seen }
}

/**
 * A row of circles for things that take turns. The one whose turn it is becomes a bar, and the bar is the clock: when it is
 * full, the next one follows.
 */
export const Turns = ({
  label,
  names,
  current,
  onTurn,
  seconds,
  running,
  className = 'bg-[#e8e8e8]',
}: {
  label: string
  names: string[]
  current: number
  onTurn: (index: number) => void
  seconds: number
  running: boolean
  className?: string
}) => (
  <ul
    aria-label={label}
    className={twMerge('flex items-center rounded-full px-3', className)}
  >
    {names.map((name, index) => (
      <li key={name} className="flex">
        <button
          type="button"
          aria-label={name}
          aria-pressed={index === current}
          onClick={() => onTurn(index)}
          className="group cursor-pointer rounded-full px-1 py-3 focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
        >
          <span
            className={twMerge(
              'block h-1.5 overflow-hidden rounded-full bg-[#c4c4c4] transition-[width,background-color] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none',
              index === current
                ? 'w-10 motion-reduce:bg-[#6b6c6e]'
                : 'w-1.5 group-hover:bg-[#8a8b8d]',
            )}
          >
            {index === current ? (
              <span
                className="block h-full origin-left animate-[fill-line_1s_linear_both] rounded-full bg-[#6b6c6e] motion-reduce:animate-none"
                style={{
                  animationDuration: `${seconds}s`,
                  animationPlayState: running ? 'running' : 'paused',
                }}
                onAnimationEnd={() => onTurn((current + 1) % names.length)}
              />
            ) : null}
          </span>
        </button>
      </li>
    ))}
  </ul>
)
