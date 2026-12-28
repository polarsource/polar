import { StaticImage } from '@/components/Image/StaticImage'
import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Button } from '@polar-sh/orbit'
import Link from 'next/link'
import { PageHero } from './PageHero'
import { Showcase } from './Showcase'

/** The headline, the way in and the vision behind it, above a picture of what Polar does. */
export const Hero = () => (
  <PageHero
    lead="Run your business"
    title="while the finances run themselves"
    body="Polar meters usage, charges customers and handles tax worldwide. Built for AI startups, and for the agents that will run them."
    actions={
      <>
        <GetStartedButton size="lg" text="Get Started" />
        <Link href="/polestar" prefetch tabIndex={-1}>
          <Button size="lg" variant="ghost">
            Our Polestar
          </Button>
        </Link>
      </>
    }
  >
    <Showcase
      tone="dark"
      fade
      ground="gray"
      title="Usage billing"
      statement={
        <>
          <span>Turn usage into revenue.</span>{' '}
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
  </PageHero>
)
