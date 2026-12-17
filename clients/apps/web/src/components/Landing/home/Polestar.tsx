import { DisplayTitle } from '../DisplayTitle'
import { Ground, PillLink } from './ground'
import { Light } from './Light'

/** Where all of this is heading, and the way to the whole of it. */
export const Polestar = () => (
  <Ground id="polestar" ruled={false} className="py-0 md:py-0">
    <div className="relative flex min-h-[36rem] flex-col justify-between gap-64 rounded-lg bg-[#111112] p-6 text-white md:min-h-[48rem] md:p-8">
      <Light name="polestar" sizes="100vw" />
      <div className="relative">
        <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
          Our Polestar
        </DisplayTitle>
      </div>
      <div className="relative flex flex-col items-start gap-8 md:flex-row md:items-end md:justify-between">
        <div className="max-w-[17em] text-[clamp(1.75rem,3.4vw,3rem)]">
          <DisplayTitle as="p" size="1em">
            <span className="block">A business that runs itself.</span>{' '}
            <span className="block text-white/60">You set the direction.</span>
          </DisplayTitle>
        </div>
        <PillLink href="/polestar" label="Read the vision" />
      </div>
    </div>
  </Ground>
)
