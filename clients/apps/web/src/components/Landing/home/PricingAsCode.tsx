import { Text } from '@polar-sh/orbit'
import { PillLink, TitledGround } from './ground'
import { Light } from './Light'
import { Points, type Point } from './Points'
import { ConfigPreview } from './previews/code'

const POINTS: Point[] = [
  {
    name: 'Made for agents',
    body: 'Ask for a new plan and get a pull request to review.',
  },
  {
    name: 'Checked by types',
    body: 'A wrong price or meter fails the build, not an invoice.',
  },
  {
    name: 'Kept as versions',
    body: 'Customers stay on the version they bought until you move them.',
  },
]

/** The catalog as a file in the repository, and what publishing a change to it does. */
export const PricingAsCode = () => (
  <TitledGround
    id="pricing-as-code"
    title="Pricing as code"
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          Your whole catalog in one file. Change a line, review it, publish.
        </Text>
        <PillLink href="/features/versioning" label="How versions work" />
      </>
    }
  >
    <div className="relative flex overflow-hidden rounded-lg pb-6 pl-6 md:pb-12 md:pl-12">
      <Light name="silver-code" sizes="(min-width: 1024px) 75vw, 100vw" />
      <ConfigPreview />
    </div>
    <Points points={POINTS} columns={3} />
  </TitledGround>
)
