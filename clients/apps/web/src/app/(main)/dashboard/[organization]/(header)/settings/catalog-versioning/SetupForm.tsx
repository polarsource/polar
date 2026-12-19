'use client'

import {
  CondensedTableCell,
  CondensedTableLine,
} from '@/components/Shared/CondensedTable'
import { toast } from '@/components/Toast/use-toast'
import { useEnableCatalogVersioning } from '@/hooks/queries/catalogs'
import { extractApiErrorMessage } from '@/utils/api/errors'
import {
  CatalogKeyRow,
  keyErrors,
  rowKey,
  suggestKeys,
} from '@/utils/catalogKeys'
import { isValidationError, schemas } from '@polar-sh/client'
import { Alert, Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { KEY_WIDTH, KeyRow } from './KeyRow'

const GROUPS: { resource: schemas['CatalogResource']; title: string }[] = [
  { resource: 'product', title: 'Products' },
  { resource: 'benefit', title: 'Benefits' },
  { resource: 'meter', title: 'Meters' },
]

const MAX_KEYS = 1000

const omit = (record: Record<string, string>, key: string) =>
  Object.fromEntries(Object.entries(record).filter(([k]) => k !== key))

export const SetupForm = ({
  organization,
  rows,
}: {
  organization: schemas['Organization']
  rows: CatalogKeyRow[]
}) => {
  const router = useRouter()
  const enable = useEnableCatalogVersioning()
  const [edited, setEdited] = useState<Record<string, string>>({})
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({})
  const [editing, setEditing] = useState<{
    key: string
    initial: string
  } | null>(null)

  const suggested = suggestKeys(rows)
  const keys = { ...suggested, ...edited }
  const localErrors = keyErrors(rows, keys)
  const errors = { ...serverErrors, ...localErrors }
  const pending = rows.filter((row) => row.externalId === null)
  const settingsHref = `/dashboard/${organization.slug}/settings/features`

  const setKey = (key: string, value: string) => {
    setEdited(
      value === suggested[key]
        ? omit(edited, key)
        : { ...edited, [key]: value },
    )
    setServerErrors(omit(serverErrors, key))
  }

  const onEnable = async () => {
    const { error } = await enable.mutateAsync({
      organization_id: organization.id,
      external_ids: pending.map((row) => ({
        resource: row.resource,
        id: row.id,
        external_id: keys[rowKey(row)],
      })),
    })
    if (error) {
      if (isValidationError(error.detail)) {
        setServerErrors(
          Object.fromEntries(
            error.detail.flatMap(({ loc, msg }) => {
              const row =
                loc[1] === 'external_ids' ? pending[Number(loc[2])] : undefined
              return row ? [[rowKey(row), msg]] : []
            }),
          ),
        )
      }
      toast({
        title: "Couldn't set up catalog versioning",
        description: extractApiErrorMessage(error),
      })
      return
    }
    toast({
      title: 'Catalog versioning is set up',
      description: 'Your catalog as it is now is the first version.',
    })
    router.push(settingsHref)
  }

  if (pending.length > MAX_KEYS) {
    return (
      <Alert
        variant="warning"
        title="This catalog is too large to set up here"
        description={`Setup works for up to ${MAX_KEYS.toLocaleString('en-US')} products, benefits and meters. This catalog has ${pending.length.toLocaleString('en-US')}.`}
      />
    )
  }

  return (
    <Box flexDirection="column" rowGap="2xl">
      <Box maxWidth={560}>
        <Text color="muted">
          Each product, benefit and meter gets a key that identifies it across
          versions. The keys below are suggested from the names. Click one to
          change it.
        </Text>
      </Box>

      {GROUPS.map(({ resource, title }) => {
        const group = rows.filter((row) => row.resource === resource)
        if (group.length === 0) return null
        return (
          <Box key={resource} as="section" flexDirection="column">
            <CondensedTableLine inset="m" desktopOnly={false} header>
              <CondensedTableCell>
                <Text color="muted">{title}</Text>
              </CondensedTableCell>
              <CondensedTableCell column={{ width: KEY_WIDTH }}>
                <Box paddingLeft="m">
                  <Text color="muted">Key</Text>
                </Box>
              </CondensedTableCell>
            </CondensedTableLine>
            {group.map((row) => {
              const key = rowKey(row)
              return (
                <KeyRow
                  key={key}
                  row={row}
                  value={row.externalId ?? keys[key]}
                  error={errors[key]}
                  editing={editing?.key === key}
                  onChange={(value) => setKey(key, value)}
                  onEdit={() => setEditing({ key, initial: keys[key] })}
                  onDone={() => setEditing(null)}
                  onCancel={() => {
                    if (editing) setKey(key, editing.initial)
                    setEditing(null)
                  }}
                />
              )
            })}
          </Box>
        )
      })}

      <Box
        flexDirection={{ base: 'column', md: 'row' }}
        alignItems={{ md: 'end' }}
        justifyContent="between"
        gap="xl"
      >
        <Box maxWidth={400}>
          <Text color="muted">
            Enabling makes your catalog as it is now the first version. After
            that, changes are saved to a draft and go live when you publish it.
            Keys can&apos;t be changed once enabled.
          </Text>
        </Box>
        <Box gap="s" flexShrink={0}>
          <Link href={settingsHref}>
            <Button variant="ghost">Cancel</Button>
          </Link>
          <Button
            onClick={onEnable}
            loading={enable.isPending}
            disabled={Object.keys(localErrors).length > 0}
          >
            Enable catalog versioning
          </Button>
        </Box>
      </Box>
    </Box>
  )
}
