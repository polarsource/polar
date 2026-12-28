import GetStartedButton from '@/components/Auth/GetStartedButton'
import { Button } from '@polar-sh/orbit'
import Link from 'next/link'
import { HeroFigure } from './HeroFigure'
import { PageHero } from './PageHero'

/** The headline, the way in and the vision behind it, above the headline as it happens. */
export const Hero = () => (
  <PageHero
    lead="You build"
    title="Polar runs the business"
    body="The business foundation for autonomous AI companies."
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
    <HeroFigure />
  </PageHero>
)
