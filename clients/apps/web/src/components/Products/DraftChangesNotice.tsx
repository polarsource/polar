'use client'

import {
  DraftGlyph,
  versionsHref,
} from '@/components/Layout/Dashboard/CatalogHoverCard'
import { useCatalogs } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'

const NOUNS = { products: 'product', benefits: 'benefit', meters: 'meter' }

type Resource = keyof typeof NOUNS

// "1 new and 2 changed products"
export const draftChangesSummary = (
  counts: schemas['CatalogChangeCounts'],
  resource: Resource,
) => {
  const parts = (
    [
      ['new', counts.added_count],
      ['changed', counts.changed_count],
      ['removed', counts.removed_count],
    ] as const
  ).filter(([, count]) => count > 0)
  if (!parts.length) return null
  const total = parts.reduce((sum, [, count]) => sum + count, 0)
  const list = parts
    .map(([label, count]) => `${count} ${label}`)
    .join(', ')
    .replace(/, ([^,]*)$/, ' and $1')
  return `${list} ${NOUNS[resource]}${total === 1 ? '' : 's'}`
}

const useDraftChanges = (
  organization: schemas['Organization'],
  resource: Resource,
) => {
  const { data } = useCatalogs(organization.id, 1, 1)
  const draft = data?.items.find(({ status }) => status === 'draft')
  const summary =
    draft && draftChangesSummary(draft.changes[resource], resource)
  return draft && summary
    ? { href: versionsHref(organization, draft), summary }
    : null
}

export const DraftChangesStrip = ({
  organization,
  resource,
}: {
  organization: schemas['Organization']
  resource: Resource
}) => {
  const changes = useDraftChanges(organization, resource)
  if (!changes) return null

  return (
    <Box
      alignItems="center"
      justifyContent="between"
      columnGap="l"
      paddingHorizontal="l"
      paddingVertical="m"
      borderRadius="l"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Box alignItems="center" columnGap="s" minWidth={0}>
        <DraftGlyph />
        <Text as="span" truncate>
          Your draft has {changes.summary}.
        </Text>
      </Box>
      <Link href={changes.href}>
        <Box
          as="span"
          display="flex"
          alignItems="center"
          columnGap="xs"
          color="text-primary"
        >
          <Text as="span" color="inherit" wrap="nowrap">
            Review draft
          </Text>
          <ArrowRight className="size-4" />
        </Box>
      </Link>
    </Box>
  )
}

// For the narrow side lists: pinned below the list.
export const DraftChangesCard = ({
  organization,
  resource,
}: {
  organization: schemas['Organization']
  resource: Resource
}) => {
  const changes = useDraftChanges(organization, resource)
  if (!changes) return null

  return (
    <Box padding="m" flexShrink={0}>
      <Link href={changes.href} className="w-full">
        <Box
          flexDirection="column"
          rowGap="xs"
          padding="m"
          borderRadius="l"
          borderWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
          backgroundColor={{
            base: 'background-primary',
            hover: 'background-secondary',
          }}
        >
          <Box alignItems="center" columnGap="s">
            <DraftGlyph />
            <Text as="span">Unpublished draft</Text>
          </Box>
          <Text as="span" color="muted">
            {changes.summary}
          </Text>
          <Box alignItems="center" columnGap="xs" paddingTop="xs">
            <Text as="span" wrap="nowrap">
              Review draft
            </Text>
            <ArrowRight className="size-4" />
          </Box>
        </Box>
      </Link>
    </Box>
  )
}
