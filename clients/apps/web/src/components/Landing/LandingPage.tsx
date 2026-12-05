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
import { Trusted } from './home/Trusted'
import { Versioning } from './home/Versioning'
import { Pricing } from './Pricing'
import { Testimonials } from './Testimonials'

export default function Page() {
  return (
    <div className="flex w-full flex-col">
      <Hero />
      <Platform />
      <Trusted />
      <Product />
      <Versioning />
      <Agents />
      <Announcement />
      <MerchantOfRecord />
      <Section>
        <FeatureCarousel />
      </Section>
      <Testimonials />
      <Pricing />
      <Closing />
    </div>
  )
}
