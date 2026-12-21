import { StaticImage } from '@/components/Image/StaticImage'
import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Button } from '@polar-sh/orbit'
import Link from 'next/link'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'
import { Points, type Point } from './Points'
import { Showcase } from './Showcase'

const GAINS: Point[] = [
  {
    name: 'Revenue that follows usage',
    body: 'Every token and agent run ends up on an invoice.',
  },
  {
    name: 'No surprise bills',
    body: 'Customers see their usage live, with credits and limits.',
  },
  {
    name: 'Nothing to build',
    body: 'Send events. Polar meters, invoices and collects.',
  },
]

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
    <div className="mt-8 w-full md:mt-16">
      <Showcase
        tone="dark"
        fade
        ground="gray"
        title="Usage billing"
        statement={
          <>
            <span>Earn more as customers use more.</span>{' '}
            <span>
              <span>Without building billing.</span>
            </span>
          </>
        }
        link={{ href: '/features/usage-billing', label: 'How it works' }}
      >
        <StaticImage
          src="/assets/landing/renders/invoice.webp"
          alt="Two sheets of paper above a plinth: an invoice for usage, and the words Ingest, Measure, Invoice, Charge."
          fill
          priority
          unoptimized
          sizes="(min-width: 1280px) 1280px, 100vw"
          className="object-cover object-top"
        />
      </Showcase>
      <div className="text-left">
        <Points points={GAINS} columns={3} />
      </div>
    </div>
  </Ground>
)
