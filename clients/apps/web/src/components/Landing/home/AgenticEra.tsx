'use client'

import { Text } from '@polar-sh/orbit'
import { ArrowLeft, ArrowRight, ArrowUpRight } from '@polar-sh/orbit/icons'
import { useState, type ComponentProps, type PropsWithChildren } from 'react'
import { twMerge } from 'tailwind-merge'
import { DisplayTitle } from '../DisplayTitle'
import { AgentGlyph, type AgentGlyphName } from './AgentGlyph'
import { Ground, PageLink, PillLink } from './ground'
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
  glyph: AgentGlyphName
  session: Session
  light: ComponentProps<typeof Light>['name']
  href: string
}

const ROLES: Role[] = [
  {
    name: 'Agent sign-up',
    body: 'An agent opens your account and hands it over.',
    glyph: 'signUp',
    session: SIGNUP,
    light: 'blue-claim',
    href: '/docs/agents/signup',
  },
  {
    name: 'Coding agents',
    body: 'One command teaches your coding agent to add billing.',
    glyph: 'build',
    session: BUILD,
    light: 'blue-build',
    href: '/docs/agents/overview',
  },
  {
    name: 'Operations over MCP',
    body: 'Run products, customers and refunds from any MCP client.',
    glyph: 'operate',
    session: OPERATE,
    light: 'blue-operate',
    href: '/docs/integrate/mcp',
  },
  {
    name: 'Agent checkout',
    body: 'A buyer’s agent pays with tools the checkout gives it.',
    glyph: 'buy',
    session: BUY,
    light: 'blue-buy',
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
                Native to any AI harness
              </DisplayTitle>
              <Text variant="body" as="p" color="inherit" wrap="pretty">
                Run Polar headless from whatever your agents run on. Over CLI,
                MCP, SDK and API.
              </Text>
              <PillLink href="/integrate" label="Integrate Polar" />
            </div>
            <ul className="flex flex-col gap-6">
              {ROLES.map(({ name, body, glyph }, index) => (
                <li key={name}>
                  <button
                    type="button"
                    aria-pressed={index === current}
                    aria-controls={PANEL}
                    onClick={() => choose(index)}
                    className={twMerge(
                      'flex cursor-pointer items-start gap-5 rounded-lg pr-3 lg:items-center transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff]',
                      index === current
                        ? 'text-[#111112]'
                        : 'text-[#767779] hover:text-[#111112]',
                    )}
                  >
                    <span
                      className={twMerge(
                        'flex size-12 shrink-0 items-center justify-center rounded-2xl transition-colors duration-300',
                        index === current ? 'bg-[#ececec]' : 'bg-[#f4f4f4]',
                      )}
                    >
                      <AgentGlyph name={glyph} />
                    </span>
                    <span className="flex flex-col text-left max-lg:py-2.5">
                      <span
                        className={twMerge(
                          'transition-[translate] duration-300 motion-reduce:transition-none',
                          index !== current && 'lg:translate-y-3',
                        )}
                      >
                        <Text variant="heading-xxs" as="span" color="inherit">
                          {name}
                        </Text>
                      </span>
                      <span
                        aria-hidden={index !== current}
                        className={twMerge(
                          'grid text-[#6b6c6e] transition-[grid-template-rows,opacity] duration-300 motion-reduce:transition-none',
                          index === current
                            ? 'grid-rows-[1fr] opacity-100'
                            : 'grid-rows-[0fr] opacity-0 lg:grid-rows-[1fr]',
                        )}
                      >
                        <span className="overflow-hidden">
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
      <div className="grid gap-x-3 gap-y-6 pt-12 md:pt-20 lg:grid-cols-2">
        <div className="flex flex-col gap-1 lg:pr-6">
          <Text variant="heading-xxs" as="h3" color="inherit">
            Integrate from your terminal
          </Text>
          <Text variant="body" as="p" color="muted" wrap="pretty">
            Hand it to your agent, or run it yourself.
          </Text>
        </div>
        <SetupGuide />
      </div>
    </Ground>
  )
}
