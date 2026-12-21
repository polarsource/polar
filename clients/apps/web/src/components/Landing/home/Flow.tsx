'use client'

import { useReducedMotion } from 'motion/react'
import { useEffect, useRef } from 'react'
import { twMerge } from 'tailwind-merge'
import { useInView } from '@/hooks/useInView'
import {
  linkAt,
  LINKS,
  nodeAt,
  NODES,
  STILL,
  type FlowGlyph,
  type FlowNode,
} from './flowData'

/** One circle each, and the lines that say what happens to it. */
const GLYPHS: Record<FlowGlyph, string> = {
  /** Coming in. */
  ring: 'M5 24h7M18.5 24h11',
  /** Counted as it passes through. */
  rings: 'M24 5v7M24 36v7M24 18.5v11',
  /** A counter, turning. */
  dial: 'M10.4 10.4l5.1 5.1M32.5 32.5l5.1 5.1M20 28l8-8',
  /** Drawn up on one line. */
  split: 'M5 24h38M24 18.5v11',
  /** A share cut across. */
  pair: 'M10.4 37.6l27.2-27.2M20 20l8 8',
  /** Going out. */
  arc: 'M36 24h7M18.5 24h11',
}

const TONES = {
  white: 'bg-white text-[#111112]',
  ink: 'bg-[#111112] text-white',
  gray: 'bg-[#dedede] text-[#111112]',
}

const STATES = NODES.map((node, index) => nodeAt(node, index, STILL))

const place = (seconds: number, stage: HTMLElement) => {
  const states = NODES.map((node, index) => nodeAt(node, index, seconds))
  stage.querySelectorAll<HTMLElement>('[data-node]').forEach((el, index) => {
    const { x, y, shown, progress } = states[index]
    el.style.left = `${x}%`
    el.style.top = `${y}%`
    el.style.opacity = `${shown}`
    el.style.scale = `${0.92 + 0.08 * shown}`
    const done = progress >= 1
    el.querySelector('[data-state]')!.textContent = done
      ? NODES[index].done
      : NODES[index].doing
    el.querySelector('[data-share]')!.textContent = done
      ? ''
      : `${Math.round(progress * 100)}%`
    el.querySelector<HTMLElement>('[data-dot]')!.style.opacity = done
      ? '1'
      : '0.3'
  })
  stage.querySelectorAll<SVGLineElement>('line').forEach((line, index) => {
    const [a, b] = LINKS[index]
    const drawn = linkAt(states[a], states[b])
    line.setAttribute('x1', `${states[a].x}`)
    line.setAttribute('y1', `${states[a].y}`)
    line.setAttribute(
      'x2',
      `${states[a].x + (states[b].x - states[a].x) * drawn}`,
    )
    line.setAttribute(
      'y2',
      `${states[a].y + (states[b].y - states[a].y) * drawn}`,
    )
  })
}

const Node = ({ node, index }: { node: FlowNode; index: number }) => {
  const { x, y, shown, progress } = STATES[index]
  const done = progress >= 1
  return (
    <div
      data-node
      className={twMerge(
        'absolute size-20 -translate-x-1/2 -translate-y-1/2 will-change-[left,top,opacity] md:size-24',
        !node.small && 'max-md:hidden',
      )}
      style={{ left: `${x}%`, top: `${y}%`, opacity: shown }}
    >
      <span className="flex size-full items-center justify-center rounded-full bg-[#f4f4f4] ring-1 ring-[#cfcfcf]">
        <span
          className={twMerge(
            'flex size-12 items-center justify-center rounded-2xl shadow-[0_1px_2px_rgba(17,17,18,0.06)] md:size-14',
            TONES[node.tone],
          )}
        >
          <svg
            viewBox="0 0 48 48"
            className="size-8 md:size-9"
            fill="none"
            stroke="currentColor"
            strokeWidth={1.25}
            aria-hidden
          >
            <circle cx={24} cy={24} r={12} />
            <path d={GLYPHS[node.glyph]} />
          </svg>
        </span>
      </span>
      <span className="absolute flex flex-col text-[11px] leading-[1.35] whitespace-nowrap tabular-nums max-md:top-full max-md:left-1/2 max-md:mt-2 max-md:-translate-x-1/2 max-md:items-center md:top-1 md:left-full md:ml-3 md:text-xs">
        <span>{node.name}</span>
        <span className="text-[#6b6c6e] max-md:hidden">{node.value}</span>
        <span className="flex items-center gap-1.5 text-[#6b6c6e]">
          <span
            data-dot
            className="size-1.5 rounded-full bg-[#111112]"
            style={{ opacity: done ? 1 : 0.3 }}
          />
          <span data-state>{done ? node.done : node.doing}</span>
          <span data-share>{done ? '' : `${Math.round(progress * 100)}%`}</span>
        </span>
      </span>
    </div>
  )
}

/** Payments, usage and invoices as Polar works through them: each arrives, is processed, links to what it leads to, and leaves. */
export const Flow = () => {
  const { ref, inView } = useInView('0px')
  const still = useReducedMotion() ?? false
  const stage = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (still || !inView || !stage.current) return
    const el = stage.current
    const began = performance.now()
    let frame = requestAnimationFrame(function tick(now) {
      place(STILL + (now - began) / 1000, el)
      frame = requestAnimationFrame(tick)
    })
    return () => cancelAnimationFrame(frame)
  }, [still, inView])

  return (
    <div
      ref={ref}
      role="img"
      aria-label="Payments, usage and invoices being processed"
      className="relative h-[26rem] w-full overflow-hidden rounded-lg bg-[#f4f4f4] text-[#111112] md:h-[34rem]"
    >
      <div ref={stage} className="absolute inset-0">
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          className="absolute inset-0 size-full"
          aria-hidden
        >
          {LINKS.map(([a, b]) => {
            const drawn = linkAt(STATES[a], STATES[b])
            return (
              <line
                key={`${a}-${b}`}
                className={twMerge(
                  (!NODES[a].small || !NODES[b].small) && 'max-md:hidden',
                )}
                x1={STATES[a].x}
                y1={STATES[a].y}
                x2={STATES[a].x + (STATES[b].x - STATES[a].x) * drawn}
                y2={STATES[a].y + (STATES[b].y - STATES[a].y) * drawn}
                stroke="#cfcfcf"
                strokeWidth={1}
                vectorEffect="non-scaling-stroke"
              />
            )
          })}
        </svg>
        {NODES.map((node, index) => (
          <Node key={node.name} node={node} index={index} />
        ))}
      </div>
    </div>
  )
}
