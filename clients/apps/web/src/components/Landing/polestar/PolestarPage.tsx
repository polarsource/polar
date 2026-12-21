import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Text } from '@polar-sh/orbit'
import type { PropsWithChildren } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { STEPS } from '../home/Cycle'
import { Ground, TitledGround } from '../home/ground'
import { Light } from '../home/Light'
import { Showcase } from '../home/Showcase'
import { Levels } from './Levels'

/** A paragraph of the vision, set large in a readable measure. */
const Passage = ({ children }: PropsWithChildren) => (
  <div className="max-w-2xl">
    <Text variant="heading-xs" as="p" color="inherit" wrap="pretty">
      {children}
    </Text>
  </div>
)

/** The four steps of the loop, as a row of small figures. */
const Loop = () => (
  <ol className="grid grid-cols-2 gap-3 pt-12 md:grid-cols-4">
    {STEPS.map(({ name, glyph }) => (
      <li
        key={name}
        className="flex flex-col gap-4 rounded-lg bg-[#f4f4f4] p-5"
      >
        <Text variant="body" as="h3" color="inherit">
          {name}
        </Text>
        <div className="flex justify-center pb-4">
          <svg
            aria-hidden
            viewBox="0 0 120 120"
            fill="none"
            stroke="currentColor"
            strokeWidth={1.25}
            className="size-24 overflow-visible"
          >
            {glyph}
          </svg>
        </div>
      </li>
    ))}
  </ol>
)

/** Where Polar is heading: the levels of autonomy, the loop behind them, and the one at the end. */
export const PolestarPage = () => (
  <article className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span)]:font-[430]!">
    <Ground
      ruled={false}
      className="flex flex-col items-center gap-12 pt-12 pb-16 text-center md:pt-32 md:pb-24"
    >
      <DisplayTitle size="clamp(2.5rem, 5vw, 4.5rem)">
        <span className="block text-[#8a8b8d]">Our Polestar</span>{' '}
        <span className="block">A business that runs itself.</span>
      </DisplayTitle>
      <div className="mt-8 w-full md:mt-16">
        <Showcase
          tone="dark"
          title="Autonomy"
          statement={
            <>
              <span>
                Cars are learning to drive themselves one level at a time.
              </span>{' '}
              <span>
                <span>Businesses will do the same.</span>
              </span>
            </>
          }
          link={{ href: '#levels', label: 'The levels' }}
        >
          <Light name="polestar" sizes="100vw" />
        </Showcase>
      </div>
    </Ground>
    <TitledGround
      id="levels"
      ruled={false}
      className="pt-0 md:pt-0"
      title={
        <>
          Six levels{' '}
          <span className="block text-[#8a8b8d]">
            from manual to self-driving
          </span>
        </>
      }
    >
      <Levels />
    </TitledGround>
    <TitledGround title="The loop">
      <Passage>
        Every autonomous system runs the same loop. Sense, understand, decide,
        act. A business senses through its events and meters. It understands its
        customers and margins from what those events add up to. It decides by
        simulating a change before making it. Then it acts, and billing is a
        side effect.
      </Passage>
      <Loop />
    </TitledGround>
    <TitledGround title="A hand on the wheel">
      <Passage>
        Autonomy starts with a hand on the wheel. You define the policy, agents
        work within it, and everything they do is open to inspection. Trust is
        earned level by level, until holding on no longer feels necessary.
      </Passage>
    </TitledGround>
    <TitledGround title="Never yours to drive">
      <Passage>
        Some of the driving should never have been yours. VAT, GST and sales tax
        are ours to handle, as your merchant of record, wherever you sell.
      </Passage>
    </TitledGround>
    <Ground className="flex flex-col items-center gap-12 py-24 text-center md:py-40">
      <DisplayTitle as="h2" size="clamp(2rem, 4vw, 3.5rem)">
        <span className="block">Level 5 is our Polestar.</span>{' '}
        <span className="block text-[#8a8b8d]">
          A business that runs itself. You set the direction.
        </span>
      </DisplayTitle>
      <GetStartedButton size="lg" text="Get Started" />
    </Ground>
  </article>
)
