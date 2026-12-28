import { AgenticEra } from './home/AgenticEra'
import { Billing } from './home/Billing'
import { Closing } from './home/Closing'
import { Cycle } from './home/Cycle'
import { Hero } from './home/Hero'
import { Limits } from './home/Limits'
import { Merchant } from './home/Merchant'
import { Metering } from './home/Metering'
import { Payments } from './home/Payments'
import { Polestar } from './home/Polestar'
import { PricingAsCode } from './home/PricingAsCode'
import { Primitives } from './home/Primitives'
import { Reveal } from './home/Reveal'
import { Story } from './home/Story'
import { Pricing } from './Pricing'

/** Where all of this is heading: the Polestar, and the loop it describes right under it. */
const Vision = () => (
  <>
    <Polestar className="pb-3 md:pb-3" />
    <Cycle />
  </>
)

/** Everything under the hero. Each fades in the first time it is scrolled to. */
const SECTIONS = [
  Story,
  Metering,
  Billing,
  Payments,
  Merchant,
  Limits,
  Primitives,
  PricingAsCode,
  AgenticEra,
  Vision,
  Pricing,
  Closing,
]

/** The homepage, one section after another. */
export default function Page() {
  return (
    <div className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span)]:font-[430]!">
      <Hero />
      {SECTIONS.map((Section, index) => (
        <Reveal key={index}>
          <Section />
        </Reveal>
      ))}
    </div>
  )
}
