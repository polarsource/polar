import GetStartedButton from '@/components/Auth/GetStartedButton'
import { StaticImage } from '@/components/Image/StaticImage'
import { Button, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { AgentSession } from '../versioning/AgentSession'
import { Section, SectionHead } from '../versioning/kit'
import { Pipeline } from '../versioning/Pipeline'
import { VersionGraph } from '../versioning/VersionGraph'
import { VersionHistory } from '../versioning/VersionHistory'
import { VersioningHero } from '../versioning/VersioningHero'
import { FeatureCTA, FeaturePageLayout } from './FeaturePageLayout'

/** The docs live on their own app, so this is a plain link, as the other feature pages have it. */
const DOCS = '/docs/features/pricing-as-code/overview'

export const VersioningPage = () => (
  <FeaturePageLayout>
    <Box
      as="section"
      width="100%"
      paddingTop={{ base: 'm', md: '3xl' }}
      paddingBottom={{ base: '3xl', md: '5xl' }}
    >
      <Box
        width="100%"
        flexDirection="column"
        rowGap={{ base: '3xl', md: '4xl' }}
      >
        <Box flexDirection="column" alignItems="start" rowGap="3xl">
          <Box flexDirection="column">
            <Heading level={1} size="m" textWrap="balance">
              Pricing as Code
            </Heading>
            <Heading as="p" size="m" color="text-secondary" textWrap="balance">
              Manage your catalog from a versioned file
            </Heading>
          </Box>
          <Box alignItems="center" columnGap="m">
            <GetStartedButton size="lg" text="Get Started" />
            <Button asChild size="lg" variant="secondary">
              <a href={DOCS}>Documentation</a>
            </Button>
          </Box>
        </Box>
        <VersioningHero />
      </Box>
    </Box>

    <Section>
      <div className="grid grid-cols-1 gap-12 lg:grid-cols-12 lg:gap-8">
        <div className="flex flex-col justify-start gap-12 lg:col-span-5 lg:col-start-8 lg:row-start-1">
          <SectionHead
            title="Let agents manage pricing"
            description="Your catalog lives in one config file next to your code. Describe what you want, and Polar works out what has to change."
          />
          <AgentSession />
        </div>
        <div className="relative aspect-4/5 w-full overflow-hidden rounded-lg lg:col-span-6 lg:col-start-1 lg:row-start-1">
          <StaticImage
            src="/assets/landing/versioning/poster-2.webp"
            alt="Two folded dark posters: one reading Price adjustment on Pro product with a large 12, the other a polar.config.ts sheet for Version 12 with one price changed from 29 to 39 dollars"
            fill
            sizes="(min-width: 1024px) 50vw, 100vw"
            className="object-cover"
            unoptimized
          />
        </div>
      </div>
    </Section>

    <Section>
      <div className="flex flex-col items-center gap-16">
        <SectionHead
          center
          title="Validate, draft, publish"
          description="Three commands to manage your pricing. Every price change is validated before it ships as a new version."
        />
        <Pipeline />
      </div>
    </Section>

    <Section>
      <div className="grid grid-cols-1 gap-12 lg:grid-cols-12 lg:gap-8">
        <div className="flex flex-col justify-start gap-12 lg:col-span-5">
          <SectionHead
            title="Every change, field by field"
            description="Each publish adds a version to the catalog’s history. Open any one to see what it changed, old values beside the new."
          />
          <VersionHistory />
        </div>
        <div className="relative aspect-4/5 w-full overflow-hidden rounded-lg lg:col-span-6 lg:col-start-7">
          <StaticImage
            src="/assets/landing/versioning/history.webp"
            alt="A stack of dark sheets, one per catalog version, each labelled with its change and the date it was published"
            fill
            sizes="(min-width: 1024px) 50vw, 100vw"
            className="object-cover"
            unoptimized
          />
        </div>
      </div>
    </Section>

    <Section>
      <div className="flex flex-col gap-16">
        <div className="grid grid-cols-1 items-end gap-12 lg:grid-cols-12 lg:gap-8">
          <div className="lg:col-span-6">
            <SectionHead
              title="Customers keep the price they signed up for"
              description="Publishing changes what new customers pay. Everyone else keeps renewing at their current price, with the benefits they already have. You're in control over when existing customers move to your new pricing."
            />
          </div>
          <div className="relative aspect-4/3 w-full overflow-hidden rounded-lg lg:col-span-5 lg:col-start-8">
            <StaticImage
              src="/assets/landing/versioning/archive.webp"
              alt="Versions 10, 11 and 12 laid out as cards, the older two marked Archived"
              fill
              sizes="(min-width: 1024px) 40vw, 100vw"
              className="object-cover"
              unoptimized
            />
          </div>
        </div>
        <VersionGraph />
      </div>
    </Section>

    <FeatureCTA
      title="Version your next price change"
      description="Pricing as Code is now available"
    />
  </FeaturePageLayout>
)
