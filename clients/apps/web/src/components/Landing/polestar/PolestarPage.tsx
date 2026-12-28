import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Text } from '@polar-sh/orbit'
import type { PropsWithChildren } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { Cycle } from '../home/Cycle'
import { Ground, TitledGround } from '../home/ground'
import { Light } from '../home/Light'
import { PageHero } from '../home/PageHero'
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

/** Where Polar is heading: the levels of autonomy, the loop behind them, and the one at the end. */
export const PolestarPage = () => (
  <article className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span)]:font-[430]!">
    <PageHero lead="Our Polestar" title="A business that runs itself">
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
    </PageHero>
    <TitledGround
      id="levels"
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
    <TitledGround title="The loop" className="pb-12 md:pb-16">
      <Passage>
        Every autonomous system runs the same loop. Sense, understand, decide,
        act. A business senses through its events and meters. It understands its
        customers and margins from what those events add up to. It decides by
        simulating a change before making it. Then it acts, and billing is a
        side effect.
      </Passage>
    </TitledGround>
    <Cycle />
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
          A business that runs itself.
        </span>
      </DisplayTitle>
      <GetStartedButton size="lg" text="Get Started" />
    </Ground>
  </article>
)
