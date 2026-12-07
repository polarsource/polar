import GetStartedButton from '@/components/Auth/GetStartedButton'
import { StaticImage } from '@/components/Image/StaticImage'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { AgentSession } from '../versioning/AgentSession'
import { Note, Section, SectionHead } from '../versioning/kit'
import { Pipeline } from '../versioning/Pipeline'
import { VersionGraph } from '../versioning/VersionGraph'
import { VersionCard, VersioningHero } from '../versioning/VersioningHero'
import { FeatureCTA, FeaturePageLayout } from './FeaturePageLayout'

/** The docs live on their own app, so this is a plain link, as the other feature pages have it. */
const DOCS = '/docs/features/pricing-as-code/overview'

const DECLARATIVE = [
  [
    'The file is the catalog',
    'It states what you sell, not the steps to get there.',
  ],
  [
    'Skills included',
    'Agent skills teach your coding agent to write, validate and publish it.',
  ],
] as const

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
            <Text variant="heading-m" as="h1" wrap="balance">
              Versioned pricing as code
            </Text>
            <Text variant="heading-m" as="p" color="muted" wrap="balance">
              Edit a file. Publish a version.
            </Text>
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
        <div className="flex flex-col justify-between gap-12 lg:col-span-5 lg:col-start-8 lg:row-start-1">
          <SectionHead
            title="Declare your pricing, and let agents change it"
            description="Meters, benefits, products and prices are declared in one config file next to your code. You describe the catalog you want, and Polar works out what has to change."
          />
          <AgentSession />
          <dl className="grid grid-cols-1 gap-x-8 sm:grid-cols-2">
            {DECLARATIVE.map(([title, description]) => (
              <Note key={title} title={title} description={description} />
            ))}
          </dl>
        </div>
        <div className="relative aspect-4/5 w-full overflow-hidden rounded-lg lg:col-span-6 lg:col-start-1 lg:row-start-1">
          <StaticImage
            src="/assets/landing/versioning/config-text.webp"
            alt="Three dark sheets fanned on a diagonal, the top one printed with polar.config.ts and one price changed from 29 to 39 dollars"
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
          description="Three commands take a change from the file to your customers. You read the difference before anything goes live."
        />
        <Pipeline />
      </div>
    </Section>

    <Section>
      <div className="grid grid-cols-1 gap-12 lg:grid-cols-12 lg:gap-8">
        <div className="flex flex-col justify-between gap-12 lg:col-span-5">
          <SectionHead
            title="Every change, field by field"
            description="A few edited lines become a version anyone can read. Old values sit beside the new ones."
          />
          <VersionCard />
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
              title="Customers stay on what they bought"
              description="Publishing never moves a subscriber. Each version keeps serving the customers who bought from it, at the price they agreed to."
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
      title="Make your next pricing change a version"
      description="Config files are in early beta."
    />
  </FeaturePageLayout>
)
