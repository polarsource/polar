'use client'

import { DashboardBody } from '@/components/Layout/DashboardLayout'
import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import {
  useMerchantMigration,
  usePanTransfer,
} from '@/hooks/queries/merchantMigrations'
import { schemas } from '@polar-sh/client'
import { Alert, Spinner, Status, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { BenefitsStep } from '../benefits/BenefitsStep'
import { useBenefitsOnly } from '../benefitsOnly'
import { PanTransferPanel } from '../cards/PanTransferPanel'
import { ImportedStep } from '../ImportedStep'
import { MigrationStepper } from '../MigrationStepper'
import { PrecheckPanel } from '../PrecheckPanel'
import { ReviewTable } from '../review/ReviewTable'
import { SOURCE_LABELS, sourceAccountLabel } from '../sources'
import {
  currentStepDef,
  MigrationStepDef,
  OWNER_LABELS,
  visibleMigrationStep,
} from '../steps'
import { SwitchPanel } from '../switch/SwitchPanel'

interface Props {
  migrationId: string
}

export default function MigrationDetailPage({ migrationId }: Props) {
  const organization = useDashboardOrganization()
  const {
    data: migration,
    isLoading,
    isError,
  } = useMerchantMigration(migrationId)

  return (
    <DashboardBody
      parents={[
        {
          label: 'Migrations',
          href: `/dashboard/${organization.slug}/settings/migrations`,
        },
      ]}
      title={migration ? SOURCE_LABELS[migration.source_platform] : 'Migration'}
      header={migration ? <SourceMeta migration={migration} /> : undefined}
    >
      {isLoading ? (
        <Box padding="3xl" alignItems="center" justifyContent="center">
          <Spinner />
        </Box>
      ) : isError ? (
        <Alert
          variant="danger"
          title="We couldn't load this migration"
          description="Something went wrong. Please refresh the page and try again."
        />
      ) : !migration ? (
        <Text color="muted">This migration no longer exists.</Text>
      ) : (
        <MigrationLoaded migration={migration} />
      )}
    </DashboardBody>
  )
}

function SourceMeta({
  migration,
}: {
  migration: schemas['MerchantMigration']
}) {
  const connected = migration.source_connected
  const accountLabel = sourceAccountLabel(migration)
  const livemode = migration.source?.livemode as boolean | undefined
  const connectedStatus =
    livemode === undefined ? 'Connected' : livemode ? 'Live' : 'Test'
  return (
    <Box alignItems="center" columnGap="s">
      {accountLabel && <Text color="muted">{accountLabel}</Text>}
      <Status
        status={connected ? connectedStatus : 'Not connected'}
        color="gray"
        size="small"
      />
    </Box>
  )
}

function MigrationLoaded({
  migration,
}: {
  migration: schemas['MerchantMigration']
}) {
  const needsPan = migration.step === 'copy_cards'
  const pan = usePanTransfer(needsPan ? migration.id : '')
  const panCurrentStepKey = pan.data?.current_step_key ?? null
  const benefitsOnly = useBenefitsOnly(migration)

  if ((needsPan && pan.isLoading) || benefitsOnly === null) {
    return (
      <Box padding="3xl" alignItems="center" justifyContent="center">
        <Spinner />
      </Box>
    )
  }

  return (
    <Box as="section" flexDirection="column" rowGap="2xl">
      <MigrationStepper
        migration={migration}
        panCurrentStepKey={panCurrentStepKey}
        benefitsOnly={benefitsOnly}
      />
      <StepContent
        migration={migration}
        panCurrentStepKey={panCurrentStepKey}
        benefitsOnly={benefitsOnly}
      />
    </Box>
  )
}

function StepContent({
  migration,
  panCurrentStepKey,
  benefitsOnly,
}: {
  migration: schemas['MerchantMigration']
  panCurrentStepKey: string | null
  benefitsOnly: boolean
}) {
  if (!migration.source_connected) {
    return (
      <Text color="muted">
        Connect your billing provider to start the migration.
      </Text>
    )
  }
  const def = currentStepDef(migration, panCurrentStepKey, benefitsOnly)
  switch (visibleMigrationStep(migration, panCurrentStepKey)) {
    // The stepper shows a connected migration as assessing, but nothing is
    // staged until the first pre-check runs.
    case 'source_setup':
      return (
        <Box flexDirection="column" rowGap="l">
          <StepHeading def={def} />
          <PrecheckPanel migration={migration} />
        </Box>
      )
    case 'pre_check':
      return <ReviewTable migrationId={migration.id} />
    // No `StepHeading`: the handoff panel is its own heading.
    case 'create_catalog':
      if (migration.source_platform !== 'lemon_squeezy') {
        return <ImportedStep migrationId={migration.id} />
      }
    // Lemon Squeezy sets benefits up before moving cards.
    // falls through
    case 'set_up_benefits':
      return <BenefitsStep migration={migration} benefitsOnly={benefitsOnly} />
    case 'copy_cards':
      return (
        <Box flexDirection="column" rowGap="l">
          <StepHeading def={def} />
          <PanTransferPanel
            migrationId={migration.id}
            source={migration.source_platform}
            sourceStripeAccountId={
              migration.source?.stripe_user_id as string | undefined
            }
          />
        </Box>
      )
    case 'activate_subscriptions':
      return (
        <Box flexDirection="column" rowGap="l">
          <StepHeading def={def} />
          <SwitchPanel migrationId={migration.id} />
        </Box>
      )
    // Completing deleted the Stripe key, so the report stays but nothing can
    // be switched again.
    case 'completed':
      if (benefitsOnly) {
        return (
          <Text color="muted">
            This migration is complete. Your license keys, files and links are
            on Polar, and Polar deleted your Lemon Squeezy API key. You can edit
            them from Benefits.
          </Text>
        )
      }
      return (
        <Box flexDirection="column" rowGap="l">
          <Text variant="caption" color="muted">
            This migration is complete, and Polar deleted your API key.
            Subscriptions that didn&apos;t switch stay with your current
            provider. To move them, start a new migration.
          </Text>
          <SwitchPanel migrationId={migration.id} readOnly />
        </Box>
      )
    case 'closed':
      return (
        <Text variant="caption" color="muted">
          This migration was closed after 90 days without activity. To move
          subscriptions still with your current provider, start a new migration.
        </Text>
      )
  }

  return (
    <Box flexDirection="column" rowGap="l">
      <StepHeading def={def} />
      <Text color="muted">
        {def === null
          ? 'This migration is complete.'
          : "This step is being rolled out. We'll keep this page up to date."}
      </Text>
    </Box>
  )
}

function StepHeading({ def }: { def: MigrationStepDef | null }) {
  if (def === null) {
    return null
  }
  const owner = OWNER_LABELS[def.owner]
  return (
    <Box flexDirection="column" rowGap="xs">
      <Box alignItems="center" columnGap="s">
        <Text variant="title" as="h3">
          {def.title}
        </Text>
        {owner && <Status status={owner} color="gray" size="small" />}
      </Box>
      <Text color="muted">{def.description}</Text>
    </Box>
  )
}
