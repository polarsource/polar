'use client'

import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { useMigrationBenefits } from '@/hooks/queries/merchantMigrations'
import { schemas } from '@polar-sh/client'
import { Alert, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { plural } from '../review/importSummary'

const SHOWN_FROM: schemas['MerchantMigrationStep'][] = [
  'set_up_benefits',
  'copy_cards',
  'activate_subscriptions',
  'completed',
]

// Lemon Squeezy refuses some file downloads for good. Polar can't fetch them
// again, so only the merchant can put them on the benefit.
export function MissingFiles({
  migration,
}: {
  migration: schemas['MerchantMigration']
}) {
  const organization = useDashboardOrganization()
  const benefits = useMigrationBenefits(
    migration.id,
    migration.operation,
    migration.source_platform === 'lemon_squeezy' &&
      SHOWN_FROM.includes(migration.step),
  )
  const lacking = (benefits.data?.items ?? []).filter(
    (benefit) => benefit.missing_files.length > 0,
  )
  if (lacking.length === 0) {
    return null
  }
  const files = lacking.reduce((n, b) => n + b.missing_files.length, 0)
  const benefitsPath = `/dashboard/${organization.slug}/products/benefits`
  return (
    <Alert
      variant="warning"
      title={`Upload ${plural(files, 'file')} by hand`}
      description={
        // The description renders inside a paragraph, so only inline
        // elements go in it.
        <Box as="span" display="flex" flexDirection="column" rowGap="m">
          <Text as="span" color="muted">
            Lemon Squeezy wouldn&apos;t let Polar download these files. Buyers
            won&apos;t get them until you upload them to the benefit.
          </Text>
          {lacking.map((benefit) => (
            <Box
              as="span"
              key={benefit.id}
              display="flex"
              flexDirection="column"
            >
              <Box
                as="span"
                display="flex"
                columnGap="s"
                alignItems="baseline"
                flexWrap="wrap"
              >
                <Text as="span">{benefit.description}</Text>
                <Link
                  href={
                    benefit.benefit_id
                      ? `${benefitsPath}/${benefit.benefit_id}`
                      : `${benefitsPath}?create_benefit=true`
                  }
                >
                  {benefit.benefit_id ? 'Upload files' : 'Create benefit'}
                </Link>
              </Box>
              <Text as="span" variant="caption" color="muted">
                {benefit.missing_files.join(', ')}
              </Text>
            </Box>
          ))}
        </Box>
      }
    />
  )
}
