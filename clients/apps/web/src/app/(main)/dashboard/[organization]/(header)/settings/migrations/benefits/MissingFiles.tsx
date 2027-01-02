'use client'

import { useMigrationBenefits } from '@/hooks/queries/merchantMigrations'
import { schemas } from '@polar-sh/client'
import { Alert, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { plural } from '../review/importSummary'
import { MissingFileRow } from './MissingFileRow'

const SHOWN_FROM: schemas['MerchantMigrationStep'][] = [
  'set_up_benefits',
  'copy_cards',
  'activate_subscriptions',
  'completed',
]

// Lemon Squeezy refuses some file downloads for good. Polar can't fetch them
// again, so the merchant uploads them here and Polar puts them on the benefit.
export function MissingFiles({
  migration,
}: {
  migration: schemas['MerchantMigration']
}) {
  const [added, setAdded] = useState(false)
  const benefits = useMigrationBenefits(
    migration.id,
    migration.operation,
    migration.source_platform === 'lemon_squeezy' &&
      SHOWN_FROM.includes(migration.step),
  )
  const lacking = (benefits.data?.items ?? []).filter(
    (benefit) => benefit.missing_files.length > 0,
  )
  if (benefits.isError) {
    return (
      <Alert
        variant="danger"
        title="Couldn't load the files to upload"
        description="Reload the page to try again."
      />
    )
  }
  if (lacking.length === 0) {
    return added ? (
      <Alert
        variant="info"
        title="All files uploaded"
        description="Buyers get them with their benefits."
      />
    ) : null
  }
  const left = lacking.reduce((n, b) => n + b.missing_files.length, 0)
  return (
    <Box
      flexDirection="column"
      padding="xl"
      rowGap="l"
      borderRadius="l"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      backgroundColor="background-card"
    >
      <Box alignItems="start" justifyContent="between" columnGap="l">
        <Box flexDirection="column" rowGap="xs">
          <Text variant="title" as="h3">
            Finish copying your files
          </Text>
          <Text color="muted">
            Lemon Squeezy wouldn&apos;t let Polar download these. Upload them
            here and Polar adds them to the benefit, so buyers get them too.
          </Text>
        </Box>
        <Text color="muted" wrap="nowrap">
          {plural(left, 'file')} left
        </Text>
      </Box>
      {lacking.map((benefit) => (
        <Box key={benefit.id} flexDirection="column" rowGap="s">
          <Box columnGap="s" alignItems="baseline" flexWrap="wrap">
            <Text variant="label" as="h4">
              {benefit.description}
            </Text>
            {!benefit.benefit_id && (
              <Text variant="caption" color="muted">
                Polar creates this benefit with your first upload. Past buyers
                don&apos;t get it on their own: grant it to them by hand.
              </Text>
            )}
          </Box>
          <Box
            as="ul"
            flexDirection="column"
            borderTopWidth={1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            {benefit.missing_files.map((name) => (
              <MissingFileRow
                key={name}
                migrationId={migration.id}
                benefitId={benefit.id}
                name={name}
                size={
                  benefit.files.find((file) => file.name === name)?.size ?? null
                }
                onAdded={() => setAdded(true)}
              />
            ))}
          </Box>
        </Box>
      ))}
    </Box>
  )
}
