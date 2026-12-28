import {
  Button,
  Footer,
  Intro,
  Text,
  WrapperPolar,
} from '../components/foundation'
import InfoBox from '../components/InfoBox'
import type { schemas } from '../types'

export function MerchantMigrationSwitchReady({
  email,
  organization_name,
  source_platform,
  migration_url,
}: schemas['MerchantMigrationSwitchReadyProps']) {
  return (
    <WrapperPolar preview="Your saved cards are on Polar. You can switch billing now.">
      <Intro headline="Ready to switch billing to Polar">
        Card movement for{' '}
        <Text as="span" weight="bold">
          {organization_name}
        </Text>{' '}
        is done: your customers' saved cards have moved from {source_platform}{' '}
        to Polar.
      </Intro>
      <Text>
        The next step is yours: pick the subscriptions to switch. Polar starts
        billing them on their next renewal date and stops them at{' '}
        {source_platform}.
      </Text>
      <InfoBox title="Switching can't be undone" variant="warning">
        <Text noMargin>
          Once a subscription is switched, its charges happen on Polar.
        </Text>
      </InfoBox>
      <Button href={migration_url}>Switch subscriptions</Button>
      <Text>
        If you have any questions, just reply to this email and our team will
        help.
      </Text>
      <Footer email={email} />
    </WrapperPolar>
  )
}

MerchantMigrationSwitchReady.PreviewProps = {
  email: 'admin@acme.com',
  organization_name: 'Acme Inc.',
  source_platform: 'Lemon Squeezy',
  migration_url:
    'https://polar.sh/dashboard/acme-inc/settings/migrations/2b8f0c4e-5a1d-4a6e-9c3b-7d2e1f0a9b8c',
}

export default MerchantMigrationSwitchReady
