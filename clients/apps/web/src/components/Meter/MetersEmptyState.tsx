'use client'

import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { Button, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight, Plus } from '@polar-sh/orbit/icons'
import Link from 'next/link'

const GUIDE_URL = 'https://polar.sh/docs/features/usage-based-billing/meters'

// Usage rising over a few periods, as the mark above the title.
const BARS = [45, 58, 52, 68, 62, 82, 100]

const MARK_HEIGHT = 24

const Mark = () => (
  <Box
    alignItems="end"
    justifyContent="center"
    gap="xs"
    padding="m"
    borderRadius="m"
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
    backgroundColor="background-secondary"
  >
    {BARS.map((height, index) => (
      <span
        key={index}
        className={`block w-1.5 rounded-sm ${index === BARS.length - 1 ? 'bg-blue-500' : 'dark:bg-polar-600 bg-gray-300'}`}
        style={{
          height: `${Math.round((height / Math.max(...BARS)) * MARK_HEIGHT)}px`,
        }}
      />
    ))}
  </Box>
)

export const MetersEmptyState = () => {
  const organization = useDashboardOrganization()
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  const createHref = `/dashboard/${organization.slug}/products/meters/create`

  return (
    <Box
      flexDirection="column"
      rowGap="2xl"
      width="100%"
      maxWidth={520}
      marginHorizontal="auto"
      paddingVertical="5xl"
    >
      <Box flexDirection="column" alignItems="start" rowGap="l">
        <Mark />
        <Box flexDirection="column" rowGap="xs">
          <Heading level={1} size="xxs">
            Bill for what your customers use
          </Heading>
          <Text color="text-secondary" textWrap="pretty">
            Meters turn the events your product sends into usage you can charge
            for.
          </Text>
        </Box>
        <Box alignItems="center" gap="l">
          {!managedAsCode && (
            <Link href={createHref}>
              <Button size="sm" wrapperClassNames="gap-1.5">
                <Plus className="size-3.5" />
                New meter
              </Button>
            </Link>
          )}
          <a
            href={GUIDE_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1"
          >
            <Text color="text-secondary">How metering works</Text>
            <Box color="text-tertiary">
              <ArrowUpRight className="size-3.5" />
            </Box>
          </a>
        </Box>
      </Box>

      {managedAsCode && (
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          Meters are managed as code for this organization
        </Text>
      )}
    </Box>
  )
}
