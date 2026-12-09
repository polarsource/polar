'use client'

import { Field } from '@/components/Events/EventDetailField'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { useCatalog, useCatalogConfig } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { useId, useState } from 'react'
import { settingsGroups } from './format'
import { VersionStatus } from '../VersionStatus'
import { Expandable, ToggleChevron } from '@/components/Shared/Expandable'

type Catalog = schemas['Catalog']
type Settings = schemas['ConfigExportDocument']['settings']
type SettingsGroup = ReturnType<typeof settingsGroups>[number]

// Nothing until the version has loaded, or when it belongs to another
// organization.
export const useVersionProperties = (
  organization: schemas['Organization'],
  catalogId: string,
) => {
  const { data: catalog } = useCatalog(catalogId)
  const { data: parent } = useCatalog(catalog?.parent_id)
  const { data: exported } = useCatalogConfig(organization.id, catalog?.id)
  if (!catalog || catalog.organization_id !== organization.id) return null
  return { catalog, parent, settings: exported?.config.settings }
}

const SettingsGroupSection = ({
  group: { title, summary, rows },
}: {
  group: SettingsGroup
}) => {
  const [expanded, setExpanded] = useState(false)
  const panelId = useId()
  return (
    <Box
      flexDirection="column"
      paddingHorizontal="l"
      paddingVertical="l"
      borderTopWidth={1}
      borderStyle="solid"
      borderColor="border-secondary"
    >
      <button
        type="button"
        className="w-full cursor-pointer text-left"
        aria-expanded={expanded}
        aria-controls={panelId}
        onClick={() => setExpanded((open) => !open)}
      >
        <Box as="span" display="flex" flexDirection="column" rowGap="s">
          <Box
            as="span"
            display="flex"
            justifyContent="between"
            alignItems="center"
            columnGap="m"
          >
            <Text color="text-secondary">{title}</Text>
            <ToggleChevron expanded={expanded} />
          </Box>
          <Text>{summary}</Text>
        </Box>
      </button>
      <Expandable expanded={expanded} id={panelId}>
        {/* The panel is too narrow for a label and its value side by side. */}
        <Box flexDirection="column" rowGap="m" pt="l">
          {rows.map(({ field, label, value }) => (
            <Box key={field} flexDirection="column">
              <Text color="text-secondary">{label}</Text>
              <Text>{value}</Text>
            </Box>
          ))}
        </Box>
      </Expandable>
    </Box>
  )
}

// The version at a glance, in the panel beside what it changed.
export const VersionProperties = ({
  organization,
  catalog,
  parent,
  settings,
}: {
  organization: schemas['Organization']
  catalog: Catalog
  parent?: Catalog
  settings?: Settings
}) => {
  return (
    <Box flexDirection="column">
      <Box paddingHorizontal="l" paddingTop="m">
        <Text fontSize={3} lineClamp={1}>
          {catalog.name ?? 'Untitled'}
        </Text>
      </Box>
      <Box flexDirection="column" paddingHorizontal="l" paddingVertical="m">
        <Field label="Status">
          <VersionStatus status={catalog.status} />
        </Field>
        <Field label="Published">
          {catalog.published_at ? (
            <EventTimestamp timestamp={catalog.published_at} />
          ) : (
            <Text color="text-secondary">Not published</Text>
          )}
        </Field>
        {parent ? (
          <Field label="Previous">
            <Link
              href={`/dashboard/${organization.slug}/products/versions/${parent.id}`}
              className="min-w-0"
            >
              <Box
                as="span"
                display="flex"
                color={{ base: 'text-primary', hover: 'text-secondary' }}
                transitionProperty="colors"
                transitionDuration="fast"
              >
                <Text as="span" color="inherit" lineClamp={1}>
                  {parent.name ?? 'Untitled'}
                </Text>
              </Box>
            </Link>
          </Field>
        ) : null}
      </Box>
      {settings
        ? settingsGroups(settings).map((group) => (
            <SettingsGroupSection key={group.title} group={group} />
          ))
        : null}
    </Box>
  )
}
