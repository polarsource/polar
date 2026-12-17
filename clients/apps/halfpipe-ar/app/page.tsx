import { Box } from '@polar-sh/orbit/Box'
import { Text } from '@polar-sh/orbit/Text'
import Link from 'next/link'
import { organizationKey, platform } from '../lib/platform'
import { polarRequest } from '../lib/rate-limit'
import { createOrganization } from './actions'
import { SubmitButton } from './submit-button'

export const dynamic = 'force-dynamic'

export default async function Page() {
  const api = platform?.organizations
  const organizations = api
    ? await polarRequest(() => Array.fromAsync(api.iterList({ limit: 100 })))
        .then((items) =>
          items.flatMap(({ name, external_id }) => {
            const key = organizationKey(external_id)
            return key ? [{ key, name, external_id }] : []
          }),
        )
        .catch((error) => {
          console.error('Could not list platform organizations', error)
          return null
        })
    : null

  return (
    <Box as="main" className="setup card" flexDirection="column" gap="xl">
      <Text as="h1" variant="heading-l">
        Halfpipe
      </Text>
      {organizations ? (
        <>
          <Box
            as="nav"
            flexDirection="column"
            gap="s"
            aria-label="Organizations"
          >
            <Text as="h2" variant="heading-xs">
              Organizations
            </Text>
            {organizations.length === 0 && (
              <Text color="muted">
                Create your first organization to start billing.
              </Text>
            )}
            {organizations.map(({ key, name, external_id }) => (
              <Link key={key} href={`/${key}`} className="subnav-item">
                <Text as="span" weight="medium">
                  {name ?? external_id}
                </Text>
                <Text as="span" variant="caption" color="muted">
                  {external_id}
                </Text>
              </Link>
            ))}
          </Box>
          <Box
            as="form"
            action={createOrganization}
            className="form"
            flexDirection="column"
            gap="m"
          >
            <Box as="label">
              New organization
              <input
                name="name"
                placeholder="Northstar"
                minLength={3}
                required
              />
            </Box>
            <SubmitButton className="primary">Create organization</SubmitButton>
          </Box>
        </>
      ) : (
        <>
          <Text as="h2" variant="heading-xs">
            Connect your Polar platform
          </Text>
          <Text color="muted">
            {platform
              ? 'Could not load organizations. Check your CLI login, platform ID and federation policy.'
              : 'Set POLAR_PLATFORM_ID in .env.local and restart the demo.'}
          </Text>
          <pre>
            polar auth login --sandbox{'\n'}polar auth identity --sandbox
          </pre>
          <Text color="muted">
            See the Halfpipe README for the required scopes and local API setup.
          </Text>
        </>
      )}
    </Box>
  )
}
