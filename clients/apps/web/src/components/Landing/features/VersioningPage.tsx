import GetStartedButton from '@/components/Auth/GetStartedButton'
import { StaticImage } from '@/components/Image/StaticImage'
import { Button, Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { AgentSession } from '../versioning/AgentSession'
import { ConfigDiff } from '../versioning/ConfigDiff'
import { Note, Section, SectionHead } from '../versioning/kit'
import { Pipeline } from '../versioning/Pipeline'
import { VersionPanel } from '../versioning/VersionPanel'
import { VersionGraph } from '../versioning/VersionGraph'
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
      <Grid
        templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
        gap={{ base: '3xl', lg: 'l' }}
      >
        <Box
          flexDirection="column"
          justifyContent="between"
          alignItems="start"
          rowGap="3xl"
        >
          <Box flexDirection="column">
            <Text variant="heading-m" as="h1" wrap="balance">
              Pricing, versioned
            </Text>
            <Text variant="heading-m" as="p" color="muted" wrap="balance">
              Every change is a version. Customers stay on the one they bought.
            </Text>
          </Box>
          <Box alignItems="center" columnGap="m">
            <GetStartedButton size="lg" text="Get Started" />
            <a href={DOCS}>
              <Button size="lg" variant="secondary">
                Documentation
              </Button>
            </a>
          </Box>
        </Box>
        <Box
          display="block"
          position="relative"
          width="100%"
          aspectRatio="1 / 1"
          borderRadius="m"
          overflow="hidden"
        >
          <StaticImage
            src="/assets/landing/versioning/folders.jpg"
            alt="A row of black folders fanned out, labelled Version 9 to Version 12, each with the change it made"
            fill
            priority
            sizes="(min-width: 1024px) 50vw, 100vw"
            className="object-cover"
          />
        </Box>
      </Grid>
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
            src="/assets/landing/versioning/sheets.jpg"
            alt="Printed sheets of a polar.config.ts file and the output of polar config publish, lying on a dark surface"
            fill
            sizes="(min-width: 1024px) 50vw, 100vw"
            className="object-cover"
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
      <div className="flex flex-col gap-16">
        <SectionHead
          title="Every change, field by field"
          description="A few edited lines become a version anyone can read. Old values sit beside the new ones."
        />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 lg:gap-8">
          <ConfigDiff />
          <VersionPanel />
        </div>
      </div>
    </Section>

    <Section>
      <div className="flex flex-col gap-16">
        <SectionHead
          title="Customers stay on what they bought"
          description="Publishing never moves a subscriber. Each version keeps serving the customers who bought from it, at the price they agreed to."
        />
        <VersionGraph />
      </div>
    </Section>

    <FeatureCTA
      title="Make your next pricing change a version"
      description="Config files are in early beta. Start in sandbox."
    />
  </FeaturePageLayout>
)
