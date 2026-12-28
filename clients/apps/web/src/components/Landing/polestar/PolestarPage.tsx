import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Text } from '@polar-sh/orbit'
import { DisplayTitle } from '../DisplayTitle'
import { Cycle } from '../home/Cycle'
import { Ground, PROSE, SECTION_TITLE, WideGround } from '../home/ground'
import { Light } from '../home/Light'
import { PageHero } from '../home/PageHero'
import { Showcase } from '../home/Showcase'
import { Levels } from './Levels'

const PRINCIPLES = [
  {
    title: 'A hand on the wheel',
    body: 'Autonomy starts with a hand on the wheel. You define the policy, agents work within it, and everything they do is open to inspection. Trust is earned level by level, until holding on no longer feels necessary.',
    light: 'blue-operate',
  },
  {
    title: 'Never yours to drive',
    body: 'Some of the driving should never have been yours. VAT, GST and sales tax are ours to handle, as your merchant of record, wherever you sell.',
    light: 'blue-claim',
  },
]

/** Who drives what, as two panels side by side. */
const Principles = () => (
  <Ground>
    <ul className="grid gap-3 md:grid-cols-2">
      {PRINCIPLES.map(({ title, body, light }) => (
        <li
          key={title}
          className="relative flex min-h-[28rem] flex-col justify-between gap-16 overflow-hidden rounded-lg bg-[#3b4a62] p-6 text-white md:min-h-[38rem] md:p-10"
        >
          <Light name={light} sizes="(min-width: 768px) 50vw, 100vw" />
          <div className="relative">
            <DisplayTitle as="h2" size={SECTION_TITLE}>
              {title}
            </DisplayTitle>
          </div>
          <div className={`relative max-w-md md:min-h-[8.25rem] ${PROSE}`}>
            <Text variant="body" as="p" color="inherit" wrap="pretty">
              {body}
            </Text>
          </div>
        </li>
      ))}
    </ul>
  </Ground>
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
    <Ground id="levels">
      <div className="pb-10 text-center md:pb-16">
        <DisplayTitle as="h2" size={SECTION_TITLE}>
          Six levels{' '}
          <span className="block text-[#8a8b8d]">
            from manual to self-driving
          </span>
        </DisplayTitle>
      </div>
      <Levels />
    </Ground>
    <WideGround
      id="loop"
      title="The loop"
      long
      body={
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          Every autonomous system runs the same loop. Sense, understand, decide,
          act. A business senses through its events and meters. It understands
          its customers and margins from what those events add up to. It decides
          by simulating a change before making it. Then it acts, and billing is
          a side effect.
        </Text>
      }
    >
      <Cycle />
    </WideGround>
    <Principles />
    <Ground className="flex flex-col items-center gap-12 pt-8 pb-24 text-center md:pt-16 md:pb-48">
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
