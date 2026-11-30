'use client'

import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight, ChevronRight, Plus } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { Fragment } from 'react'
import {
  AGGREGATION_ICONS,
  getAggregationLabel,
  getEventNames,
} from './meterDefinition'
import { METER_TEMPLATES } from './meterTemplates'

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
          <Text variant="heading-xxs" as="h1">
            Bill for what your customers use
          </Text>
          <Text color="muted" wrap="pretty">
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
            <Text color="muted">How metering works</Text>
            <Box color="text-tertiary">
              <ArrowUpRight className="size-3.5" />
            </Box>
          </a>
        </Box>
      </Box>

      <Box flexDirection="column" rowGap="s">
        <Text variant="caption" color="muted">
          {managedAsCode
            ? 'Meters are managed as code for this organization'
            : 'Or start from a template'}
        </Text>
        <Box
          flexDirection="column"
          borderRadius="l"
          borderWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
          overflow="hidden"
        >
          {METER_TEMPLATES.map(({ key, name, meter }, index) => {
            const Icon = AGGREGATION_ICONS[meter.aggregation.func]
            const row = (
              <Box
                alignItems="center"
                gap="m"
                paddingHorizontal="l"
                paddingVertical="m"
              >
                <Box color="text-tertiary" flexShrink={0}>
                  <Icon className="size-4" />
                </Box>
                <Box flexDirection="column" minWidth={0} flexGrow={1}>
                  <Text>{name}</Text>
                  <Text variant="caption" color="muted" truncate>
                    {getAggregationLabel(meter.aggregation)} on{' '}
                    {getEventNames(meter.filter).join(', ')}
                  </Text>
                </Box>
                {!managedAsCode && (
                  <Box color="text-tertiary" flexShrink={0}>
                    <ChevronRight className="size-4" />
                  </Box>
                )}
              </Box>
            )
            return (
              <Fragment key={key}>
                {index > 0 && (
                  <Box
                    borderTopWidth={1}
                    borderStyle="solid"
                    borderColor="border-secondary"
                  />
                )}
                {managedAsCode ? (
                  row
                ) : (
                  <Link
                    href={`${createHref}?template=${key}`}
                    className="dark:hover:bg-polar-800/50 block transition-colors hover:bg-gray-50"
                  >
                    {row}
                  </Link>
                )}
              </Fragment>
            )
          })}
        </Box>
      </Box>
    </Box>
  )
}
