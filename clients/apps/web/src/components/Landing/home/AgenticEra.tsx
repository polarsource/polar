'use client'

import { Text } from '@polar-sh/orbit'
import { ArrowLeft, ArrowRight, ArrowUpRight } from '@polar-sh/orbit/icons'
import { useState, type ComponentProps, type PropsWithChildren } from 'react'
import { twMerge } from 'tailwind-merge'
import { DisplayTitle } from '../DisplayTitle'
import { AgentGlyph, type AgentGlyphName } from './AgentGlyph'
import { Ground, PageLink, PillLink } from './ground'
import { Light } from './Light'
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
  glyph: AgentGlyphName
  session: Session
  light: ComponentProps<typeof Light>['name']
  href: string
}

const ROLES: Role[] = [
  {
    name: 'They sign up',
    body: 'An agent opens the account and hands it to you.',
    glyph: 'signUp',
    session: SIGNUP,
    light: 'claim',
    href: '/docs/agents/signup',
  },
  {
    name: 'They build',
    body: 'One command equips your coding agent.',
    glyph: 'build',
    session: BUILD,
    light: 'build',
    href: '/docs/agents/overview',
  },
  {
    name: 'They operate',
    body: 'Products, customers and refunds over MCP.',
    glyph: 'operate',
    session: OPERATE,
    light: 'operate',
    href: '/docs/integrate/mcp',
  },
  {
    name: 'They buy',
    body: 'Checkout gives a buyer’s agent its own tools to pay.',
    glyph: 'buy',
    session: BUY,
    light: 'buy',
    href: '/docs/features/checkout/agents',
  },
]

const PANEL = 'agents-panel'
/** The request, three steps and the result. */
const STAGES = 5

const StepButton = ({
  label,
  onClick,
  children,
}: PropsWithChildren<{ label: string; onClick: () => void }>) => (
  <button
    type="button"
    aria-label={label}
    aria-controls={PANEL}
    onClick={onClick}
    className="flex size-11 cursor-pointer items-center justify-center rounded-full bg-[#f4f4f4] transition-colors hover:bg-[#ebebeb] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff]"
  >
    {children}
  </button>
)

/** What agents can do with Polar today, from opening the account to paying: a list, and the chosen one shown beside it. */
export const AgenticEra = () => {
  const [held, setHeld] = useState(false)
  const { ref, current, stage, choose } = usePlayback({
    count: ROLES.length,
    stages: STAGES,
    held,
  })
  const { name, href, session } = ROLES[current]

  return (
    <Ground id="agents">
      <div className="grid gap-x-3 gap-y-10 lg:grid-cols-2">
        <div className="flex flex-col justify-between gap-12">
          <div className="flex flex-col gap-12">
            <div className="flex flex-col items-start gap-6">
              <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
                Built for the agentic era
              </DisplayTitle>
              <Text variant="body" as="p" color="inherit" wrap="pretty">
                From opening the account to paying at checkout.
              </Text>
              <PillLink href="/integrate" label="Integrate Polar" />
            </div>
            <ul className="flex flex-col gap-3">
              {ROLES.map(({ name, body, glyph }, index) => (
                <li key={name}>
                  <button
                    type="button"
                    aria-pressed={index === current}
                    aria-controls={PANEL}
                    onClick={() => choose(index)}
                    className={twMerge(
                      'flex cursor-pointer items-start gap-5 rounded-lg pr-3 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff]',
                      index === current
                        ? 'text-[#111112]'
                        : 'text-[#8a8b8d] hover:text-[#111112]',
                    )}
                  >
                    <span className="flex h-11 shrink-0 items-center">
                      <AgentGlyph name={glyph} />
                    </span>
                    <span className="flex min-h-11 flex-col justify-center text-left">
                      <Text variant="heading-xxs" as="span" color="inherit">
                        {name}
                      </Text>
                      <span
                        className={twMerge(
                          'grid transition-[grid-template-rows] duration-300 motion-reduce:transition-none',
                          index === current
                            ? 'grid-rows-[1fr]'
                            : 'grid-rows-[0fr]',
                        )}
                      >
                        <span className="overflow-hidden text-[#6b6c6e]">
                          <Text variant="body" as="span" color="inherit">
                            {body}
                          </Text>
                        </span>
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
          <div className="flex gap-2 max-lg:hidden">
            <StepButton label="Previous" onClick={() => choose(current - 1)}>
              <ArrowLeft size={18} />
            </StepButton>
            <StepButton label="Next" onClick={() => choose(current + 1)}>
              <ArrowRight size={18} />
            </StepButton>
          </div>
        </div>

        <div
          id={PANEL}
          ref={ref}
          className="flex min-w-0"
          onPointerEnter={() => setHeld(true)}
          onPointerLeave={() => setHeld(false)}
          onFocus={() => setHeld(true)}
          onBlur={() => setHeld(false)}
        >
          <PageLink
            href={href}
            className="group relative flex min-h-[34rem] w-full items-center justify-center overflow-hidden rounded-lg bg-[#191a30] p-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff] md:min-h-[42rem] md:p-8"
          >
            <span className="sr-only">{name}</span>
            {ROLES.map(({ light }, index) => (
              <span
                key={light}
                className={twMerge(
                  'absolute inset-0 transition-opacity duration-500 motion-reduce:transition-none',
                  index !== current && 'opacity-0',
                )}
              >
                <Light name={light} sizes="(min-width: 1024px) 50vw, 100vw" />
              </span>
            ))}
            <span className="absolute top-3 right-3 flex size-10 items-center justify-center rounded-full bg-white text-[#111112] transition-colors group-hover:bg-[#111112] group-hover:text-white">
              <ArrowUpRight size={18} />
            </span>
            <SessionPreview key={current} session={session} stage={stage} />
          </PageLink>
        </div>
      </div>
    </Ground>
  )
}
