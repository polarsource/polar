import GetStartedButton from '@/components/Auth/GetStartedButton'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'

/** The last word, alone on the page. */
export const Closing = () => (
  <Ground>
    <div className="flex flex-col items-center gap-10 py-16 text-center md:py-28">
      <div className="text-[clamp(2rem,4.4vw,4rem)] [&_span]:leading-[1.1]">
        <DisplayTitle as="h2" size="1em">
          <span className="block">From first customer to scale.</span>{' '}
          <span className="block text-[#8a8b8d]">Start for free.</span>
        </DisplayTitle>
      </div>
      <GetStartedButton size="lg" text="Get Started" />
    </div>
  </Ground>
)
