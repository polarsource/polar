import { StaticImage } from '@/components/Image/StaticImage'
import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Button } from '@polar-sh/orbit'
import Link from 'next/link'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'

/** The headline, the way in and the vision behind it, above a picture of what Polar does. */
export const Hero = () => (
  <Ground
    ruled={false}
    className="flex flex-col items-center gap-12 pt-12 pb-16 text-center md:pt-32 md:pb-24"
  >
    <DisplayTitle size="clamp(2.5rem, 5vw, 4.5rem)">
      <span className="block text-[#8a8b8d]">You build the product.</span>{' '}
      <span className="block">Polar runs your business.</span>
    </DisplayTitle>
    <div className="flex flex-wrap items-center justify-center gap-3">
      <GetStartedButton size="lg" text="Get Started" />
      <Link href="/polestar" prefetch tabIndex={-1}>
        <Button size="lg" variant="ghost">
          Our Polestar
        </Button>
      </Link>
    </div>
    <div className="relative mt-8 aspect-[3/2] w-full overflow-hidden rounded-lg bg-[#b9b9b9] md:mt-16">
      <StaticImage
        src="/assets/landing/renders/invoice.webp"
        alt="Two sheets of paper above a plinth: an invoice for usage, and the words Ingest, Measure, Invoice, Charge."
        fill
        priority
        unoptimized
        sizes="(min-width: 1280px) 1280px, 100vw"
        className="object-cover"
      />
    </div>
  </Ground>
)
