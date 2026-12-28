'use client'

import { Text } from '@polar-sh/orbit'
import { ArrowUpRight } from '@polar-sh/orbit/icons'
import { useState, type ComponentProps } from 'react'
import { twMerge } from 'tailwind-merge'
import { DisplayTitle } from '../DisplayTitle'
import { Ground, PageLink, PillLink, PROSE, SECTION_TITLE } from './ground'
import { Light } from './Light'
import { SetupGuide } from './SetupGuide'
import {
  BUILD,
  BUY,
  OPERATE,
  SessionPreview,
  SIGNUP,
  type Session,
} from './previews/agents'
import { usePlayback } from './usePlayback'

interface Role {
  name: string
  body: string
  /** What the agent is shown doing. Without one, the panel holds the commands to set it up. */
  session?: Session
  light: ComponentProps<typeof Light>['name']
  href: string
}

const ROLES: Role[] = [
  {
    name: 'From your terminal',
    body: 'Hand it to your agent, or run it yourself.',
    light: 'blue-buy',
    href: '/integrate',
  },
  {
    name: 'Agent sign-up',
    body: 'An agent opens your account and hands it over.',
    session: SIGNUP,
    light: 'blue-claim',
    href: '/docs/agents/signup',
  },
  {
    name: 'Coding agents',
    body: 'One command teaches your coding agent to add billing.',
    session: BUILD,
    light: 'blue-build',
    href: '/docs/agents/overview',
  },
  {
    name: 'Operations over MCP',
    body: 'Run products, customers and refunds from any MCP client.',
    session: OPERATE,
    light: 'blue-operate',
    href: '/docs/integrate/mcp',
  },
  {
    name: 'Agent checkout',
    body: 'A buyer’s agent pays with tools the checkout gives it.',
    session: BUY,
    light: 'blue-buy',
    href: '/docs/features/checkout/agents',
  },
]

const LIGHTS = [...new Set(ROLES.map(({ light }) => light))]

const PANEL = 'agents-panel'
/** The request, three steps and the result. */
const STAGES = 5

/** How agents and Polar meet, from the first command to a purchase: a list, and the chosen one shown beside it. */
export const AgenticEra = () => {
  const [held, setHeld] = useState(false)
  /** Someone is working with the commands, so the slide stays. */
  const [settled, setSettled] = useState(false)
  const { ref, inView, current, stage, choose } = usePlayback({
    count: ROLES.length,
    stages: STAGES,
  })
  const { name, body, href, session, light } = ROLES[current]

  return (
    <Ground id="agents">
      <div className="grid gap-x-3 gap-y-10 lg:grid-cols-[1fr_2fr]">
        <div className="flex min-w-0 flex-col justify-between gap-12 lg:pr-6">
          <div className={`flex flex-col items-start gap-6 ${PROSE}`}>
            <DisplayTitle as="h2" size={SECTION_TITLE}>
              Ask your agent{' '}
              <span className="block text-[#8a8b8d]">to add Polar</span>
            </DisplayTitle>
            <Text variant="body" as="p" color="inherit" wrap="pretty">
              It opens the account, creates your products and writes the code.
              Or do it yourself, over CLI, MCP, SDK and API.
            </Text>
            <PillLink href="/integrate" label="Integrate Polar" />
          </div>
          <ul className="border-b border-[#e4e4e4]">
            {ROLES.map(({ name }, index) => (
              <li key={name} className="relative border-t border-[#e4e4e4]">
                {index === current ? (
                  <span
                    aria-hidden
                    className={twMerge(
                      'absolute inset-x-0 -top-px h-px origin-left bg-[#111112]',
                      !settled &&
                        'animate-[fill-line_9s_linear_both] motion-reduce:animate-none',
                    )}
                    style={{
                      animationPlayState:
                        held || !inView ? 'paused' : 'running',
                    }}
                    onAnimationEnd={() => choose(current + 1)}
                  />
                ) : null}
                <button
                  type="button"
                  aria-pressed={index === current}
                  aria-controls={PANEL}
                  onClick={() => {
                    setSettled(false)
                    choose(index)
                  }}
                  className={twMerge(
                    'w-full cursor-pointer py-4 text-left transition-colors duration-300 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#0a3cff]',
                    index === current
                      ? 'text-[#111112]'
                      : 'text-[#8a8b8d] hover:text-[#111112]',
                  )}
                >
                  <Text variant="heading-xxs" as="span" color="inherit">
                    {name}
                  </Text>
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div
          id={PANEL}
          ref={ref}
          className="relative flex min-h-[41rem] min-w-0 flex-col overflow-hidden rounded-lg bg-[#191a30] p-4 md:min-h-[44rem] md:p-8"
          onPointerEnter={() => setHeld(true)}
          onPointerLeave={() => setHeld(false)}
          onFocus={() => setHeld(true)}
          onBlur={() => setHeld(false)}
        >
          {LIGHTS.map((each) => (
            <span
              key={each}
              className={twMerge(
                'absolute inset-0 transition-opacity duration-500 motion-reduce:transition-none',
                each !== light && 'opacity-0',
              )}
            >
              <Light name={each} sizes="(min-width: 1024px) 67vw, 100vw" />
            </span>
          ))}
          <PageLink
            href={href}
            className="group absolute inset-0 rounded-lg focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-white"
          >
            <span className="sr-only">{name}</span>
            <span className="absolute top-3 right-3 flex size-10 items-center justify-center rounded-full bg-white text-[#111112] transition-colors group-hover:bg-[#111112] group-hover:text-white">
              <ArrowUpRight size={18} />
            </span>
          </PageLink>
          {session ? (
            <div className="pointer-events-none flex grow items-center justify-center">
              <SessionPreview key={current} session={session} stage={stage} />
            </div>
          ) : (
            <div className="pointer-events-none flex grow items-center justify-center max-md:pt-12">
              <div
                className="pointer-events-auto relative w-full max-w-2xl"
                onPointerDown={() => setSettled(true)}
              >
                <SetupGuide />
              </div>
            </div>
          )}
          <div
            className={`pointer-events-none relative pt-6 text-white ${PROSE}`}
          >
            <Text variant="body" as="p" color="inherit" wrap="pretty">
              {body}
            </Text>
          </div>
        </div>
      </div>
    </Ground>
  )
}
