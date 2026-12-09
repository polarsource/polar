'use client'

import {
  useMerchantMigration,
  useMerchantMigrationRecordSummary,
  useUpdateMerchantMigration,
} from '@/hooks/queries/merchantMigrations'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { ImportScopeChoice } from './ImportScopeChoice'
import { ImportScopeCounts } from './ImportScopeCounts'
import { ImportScopeNotes } from './ImportScopeNotes'
import { itemCount, SCOPE_NOTES, scopeOptions } from './importScopeCopy'

type Scope = schemas['MerchantMigrationImportScope']

// The server takes a new scope until the catalog import is behind it.
const EDITABLE_STEPS = new Set<schemas['MerchantMigrationStep']>([
  'source_setup',
  'pre_check',
  'create_catalog',
])

export function ImportScopeSection({ migrationId }: { migrationId: string }) {
  const { data: migration } = useMerchantMigration(migrationId)
  const { data: summary } = useMerchantMigrationRecordSummary(migrationId)
  const updateMigration = useUpdateMerchantMigration(migrationId)
  const [draft, setDraft] = useState<Scope | null>(null)

  if (!migration) return null

  const saved = migration.import_scope
  const choice = draft ?? saved
  const editable = EDITABLE_STEPS.has(migration.step)
  const operationOpen =
    migration.operation?.status === 'pending' ||
    migration.operation?.status === 'running'
  const counts = summary?.import_scopes ?? []
  const totals = (scope: Scope) =>
    itemCount(counts.reduce((sum, count) => sum + count[scope], 0))
  const notes = SCOPE_NOTES[migration.source_platform] ?? []

  return (
    <Box flexDirection="column" rowGap="m">
      <ImportScopeChoice
        options={scopeOptions(migration.source_platform)}
        value={choice}
        disabled={!editable || operationOpen || updateMigration.isPending}
        onChange={(next) => {
          setDraft(next)
          updateMigration.reset()
        }}
        badges={
          counts.length > 0
            ? {
                subscriptions: totals('subscriptions'),
                everything: totals('everything'),
              }
            : undefined
        }
      />
      {counts.length > 0 ? (
        <ImportScopeCounts
          counts={counts}
          scope={choice}
          source={migration.source_platform}
        />
      ) : null}
      {choice === 'everything' && notes.length > 0 ? (
        <ImportScopeNotes notes={notes} />
      ) : null}
      {editable ? (
        <Box justifyContent="end">
          <Button
            size="sm"
            disabled={choice === saved || operationOpen}
            loading={updateMigration.isPending}
            onClick={() =>
              updateMigration.mutate(
                { import_scope: choice },
                { onSuccess: () => setDraft(null) },
              )
            }
          >
            Save
          </Button>
        </Box>
      ) : (
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          Your catalog is already imported, so this can&apos;t change anymore.
        </Text>
      )}
      {updateMigration.isSuccess ? (
        <Alert
          variant="success"
          title="Saved"
          description={
            updateMigration.variables.import_scope === 'everything'
              ? 'Your whole catalog imports with your next prepare.'
              : 'Only what your subscriptions need imports with your next prepare.'
          }
          onDismiss={updateMigration.reset}
        />
      ) : null}
      {updateMigration.isError ? (
        <Alert
          variant="danger"
          title="We couldn't save what to import"
          description={updateMigration.error.message}
          onDismiss={updateMigration.reset}
        />
      ) : null}
    </Box>
  )
}
