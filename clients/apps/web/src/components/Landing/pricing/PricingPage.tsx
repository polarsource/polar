import GetStartedButton from '@/components/Auth/GetStartedButton'
import type { PropsWithChildren } from 'react'
import { Closing } from '../home/Closing'
import { TitledGround } from '../home/ground'
import { PageHero } from '../home/PageHero'
import { TIERS } from '../Pricing'
import { Calculator } from './Calculator'
import { Example, OtherFees } from './OtherFees'
import { PlanCards } from './PlanCards'

const Title = ({ lead, children }: PropsWithChildren<{ lead: string }>) => (
  <>
    {lead} <span className="block text-[#8a8b8d]">{children}</span>
  </>
)

export const PricingPage = () => (
  <article className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span,dt,dd,td,th)]:font-[430]!">
    <PageHero
      lead="Pricing."
      title="Start free, upgrade as you grow."
      actions={<GetStartedButton size="lg" text="Get Started" />}
    >
      <PlanCards tiers={TIERS} />
    </PageHero>

    <TitledGround
      id="calculator"
      title={<Title lead="Which plan">Pick the one that costs least</Title>}
    >
      <Calculator tiers={TIERS} />
    </TitledGround>

    <TitledGround
      id="fees"
      title={<Title lead="Other fees">On top of your plan</Title>}
    >
      <OtherFees />
    </TitledGround>

    <TitledGround
      id="example"
      title={<Title lead="Example">One sale, on every plan</Title>}
    >
      <Example tiers={TIERS} />
    </TitledGround>

    <Closing />
  </article>
)
