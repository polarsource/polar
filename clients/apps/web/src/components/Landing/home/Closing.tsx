import GetStartedButton from '@/components/Auth/GetStartedButton'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'

/** The last word, and the way in. */
export const Closing = () => (
  <Ground className="flex flex-col items-center gap-10 text-center md:py-40">
    <DisplayTitle as="h2" size="clamp(2rem, 3.4vw, 3rem)">
      Start by seeing your margins
    </DisplayTitle>
    <GetStartedButton size="lg" text="Get Started" />
  </Ground>
)
