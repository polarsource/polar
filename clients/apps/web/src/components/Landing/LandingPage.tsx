'use client'

import { Platform } from './chapters/Platform'
import { FeatureCarousel } from './FeatureCarousel'
import { Agents } from './home/Agents'
import { Announcement } from './home/Announcement'
import { Closing } from './home/Closing'
import { Hero } from './home/Hero'
import { Section } from './home/kit'
import { MerchantOfRecord } from './home/MerchantOfRecord'
import { Product } from './home/Product'
import { Reveal } from './home/Reveal'
import { Trusted } from './home/Trusted'
import { Versioning } from './home/Versioning'
import { Pricing } from './Pricing'
import { Testimonials } from './Testimonials'

export default function Page() {
  return (
    <div className="flex w-full flex-col">
      <noscript>
        <style>{'[data-reveal]{opacity:1!important}'}</style>
      </noscript>
      <Reveal>
        <Hero />
      </Reveal>
      <Reveal>
        <Platform />
      </Reveal>
      <Reveal>
        <Trusted />
      </Reveal>
      <Reveal>
        <Versioning />
      </Reveal>
      <Reveal>
        <Section>
          <FeatureCarousel />
        </Section>
      </Reveal>
      <Reveal>
        <Product />
      </Reveal>
      <Reveal>
        <Announcement />
      </Reveal>
      <Reveal>
        <Agents />
      </Reveal>
      <Reveal>
        <MerchantOfRecord />
      </Reveal>
      <Reveal>
        <Testimonials />
      </Reveal>
      <Reveal>
        <Pricing />
      </Reveal>
      <Reveal>
        <Closing />
      </Reveal>
    </div>
  )
}
