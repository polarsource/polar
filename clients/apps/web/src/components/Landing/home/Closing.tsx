import GetStartedButton from '@/components/Auth/GetStartedButton'
import { StaticImage } from '@/components/Image/StaticImage'
import { DisplayTitle } from '../DisplayTitle'
import { Ground, RowLink } from './ground'

const WAYS_IN = [
  { name: 'Docs', href: '/docs', body: 'Guides and reference.' },
  { name: 'Integrate', href: '/integrate', body: 'SDK, API, CLI and MCP.' },
  { name: 'Our Polestar', href: '/polestar', body: 'Where this is heading.' },
]

/** The last word and the ways in, beside the mark. */
export const Closing = () => (
  <Ground ruled={false} className="pt-0 md:pt-0">
    <div className="grid gap-3 lg:grid-cols-2">
      <div className="flex flex-col justify-between gap-24 rounded-lg bg-[#f4f4f4] p-8 md:p-14">
        <div className="flex flex-col items-start gap-8">
          <div className="text-[clamp(1.75rem,2.7vw,2.5rem)] [&_span]:leading-[1.15]">
            <DisplayTitle as="h2" size="1em">
              <span className="block">Get paid for what you build.</span>{' '}
              <span className="block text-[#8a8b8d]">Start for free.</span>
            </DisplayTitle>
          </div>
          <GetStartedButton size="lg" text="Get Started" />
        </div>
        <ul className="flex flex-col gap-2">
          {WAYS_IN.map((way) => (
            <RowLink key={way.href} href={way.href} name={way.name}>
              {way.body}
            </RowLink>
          ))}
        </ul>
      </div>
      <div className="relative aspect-[4/5] overflow-hidden rounded-lg bg-[#e4e4e4] lg:aspect-auto lg:min-h-[44rem]">
        <StaticImage
          src="/assets/landing/renders/mark.webp"
          alt="The Polar mark engraved in the corner of a metal card."
          fill
          unoptimized
          sizes="(min-width: 1024px) 50vw, 100vw"
          className="object-cover object-[50%_62%]"
        />
      </div>
    </div>
  </Ground>
)
