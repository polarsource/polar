import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Button } from '@polar-sh/orbit'
import Link from 'next/link'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'

/** The headline, the way in and the vision behind it, with the next section showing below. */
export const Hero = () => (
  <Ground
    ruled={false}
    className="flex flex-col items-center gap-12 pt-12 pb-20 text-center md:pt-32 md:pb-28"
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
  </Ground>
)
