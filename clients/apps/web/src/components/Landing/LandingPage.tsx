import { AgenticEra } from './home/AgenticEra'
import { Billing } from './home/Billing'
import { Build } from './home/Build'
import { Closing } from './home/Closing'
import { Cycle } from './home/Cycle'
import { Hero } from './home/Hero'
import { Merchant } from './home/Merchant'
import { Metering } from './home/Metering'
import { Payments } from './home/Payments'
import { Polestar } from './home/Polestar'
import { Primitives } from './home/Primitives'
import { Reveal } from './home/Reveal'
import { PricingAsCode } from './home/PricingAsCode'
import { Story } from './home/Story'
import { Pricing } from './Pricing'

/** Everything under the hero. Each fades in the first time it is scrolled to. */
const SECTIONS = [
  Story,
  Metering,
  Primitives,
  Cycle,
  Billing,
  PricingAsCode,
  Payments,
  AgenticEra,
  Merchant,
  Build,
  Polestar,
  Pricing,
  Closing,
]

/** The homepage, one section after another. */
export default function Page() {
  return (
    <div className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span)]:font-[430]!">
      <Hero />
      {SECTIONS.map((Section) => (
        <Reveal key={Section.name}>
          <Section />
        </Reveal>
      ))}
    </div>
  )
}
