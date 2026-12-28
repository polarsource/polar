import { Text } from '@polar-sh/orbit'
import { DisplayTitle } from '../DisplayTitle'
import { Ground, PillLink, PROSE, SECTION_TITLE } from './ground'
import { LivingConfig } from './LivingConfig'

/** The catalog as a file in the repository, and what changing a line of it does. */
export const PricingAsCode = () => (
  <Ground id="pricing-as-code">
    <div
      className={`flex flex-col items-center gap-6 pb-12 text-center md:pb-20 ${PROSE}`}
    >
      <DisplayTitle as="h2" size={SECTION_TITLE}>
        Pricing as code
      </DisplayTitle>
      <Text variant="body" as="p" color="inherit" wrap="balance">
        Your whole catalog in one file. Change a line, review it, publish.
      </Text>
      <PillLink href="/features/versioning" label="How versions work" />
    </div>
    <LivingConfig />
  </Ground>
)
