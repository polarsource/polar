import { AgenticEra } from './home/AgenticEra'
import { Billing } from './home/Billing'
import { Closing } from './home/Closing'
import { Core } from './home/Core'
import { GetPaid } from './home/GetPaid'
import { Hero } from './home/Hero'
import { Metering } from './home/Metering'
import { Polestar } from './home/Polestar'
import { PricingAsCode } from './home/PricingAsCode'
import { Primitives } from './home/Primitives'
import { Reveal } from './home/Reveal'
import { Story } from './home/Story'
import { Voices } from './home/Voices'
import { Worth } from './home/Worth'
import { Pricing } from './Pricing'

/**
 * Everything under the hero: what Polar is, who says so and what it tells you, then usage, payments and
 * pricing in turn, and only then how it gets into a product. Each fades in the first time it is scrolled to.
 */
const SECTIONS = [
  Story,
  Core,
  Voices,
  Worth,
  Metering,
  Billing,
  GetPaid,
  Primitives,
  PricingAsCode,
  AgenticEra,
  Polestar,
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
