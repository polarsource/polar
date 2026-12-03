import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { toast } from '@/components/Toast/use-toast'
import { useHasPermission } from '@/hooks/permissions'
import {
  useCatalogMigrationPreview,
  useLatestCatalogMigration,
  useStartCatalogMigration,
} from '@/hooks/queries/catalogs'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useEffect, useState } from 'react'
import {
  type CatalogMigrationView,
  catalogMigrationView,
} from './catalogMigrationView'

const count = (n: number) => n.toLocaleString('en-US')
const subscriptions = (n: number) =>
  `${count(n)} ${n === 1 ? 'subscription' : 'subscriptions'}`
const customers = (n: number) =>
  `${count(n)} ${n === 1 ? 'customer' : 'customers'}`

const IdleBanner = ({
  title,
  description,
  onMigrate,
}: {
  title: string
  description: string
  onMigrate: () => void
}) => (
  <Box
    flexDirection={{ base: 'column', md: 'row' }}
    alignItems={{ base: 'start', md: 'center' }}
    justifyContent="between"
    columnGap="2xl"
    rowGap="l"
    paddingVertical="l"
    paddingHorizontal="xl"
    borderRadius="l"
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  >
    <Box flexDirection="column" rowGap="xs" minWidth={0}>
      <Text variant="title">{title}</Text>
      <Text color="muted">{description}</Text>
    </Box>
    <Box flexShrink={0}>
      <Button onClick={onMigrate}>Move to current version</Button>
    </Box>
  </Box>
)

// What the banner shows for each state of a migration, without fetching.
export const CatalogMigrationStatus = ({
  view,
  onMigrate,
  onDismiss,
}: {
  view: CatalogMigrationView
  onMigrate: () => void
  onDismiss: () => void
}) => {
  switch (view.kind) {
    case 'none':
      return null
    case 'idle': {
      const { subscriptions_count, customers_count } = view.preview
      return subscriptions_count > 0 ? (
        <IdleBanner
          title={`${subscriptions(subscriptions_count)} ${subscriptions_count === 1 ? 'is on an older version' : 'are on older versions'}`}
          description={
            customers_count > 0
              ? 'Each one switches at its next renewal. Credits on older meters move too.'
              : 'Each one switches at its next renewal.'
          }
          onMigrate={onMigrate}
        />
      ) : (
        <IdleBanner
          title="Some customers have credits on older meters"
          description="Move their unused credits to the current version's meters."
          onMigrate={onMigrate}
        />
      )
    }
    case 'running': {
      const scheduled = view.migration.subscriptions_count
      const moved = view.migration.customers_count
      return (
        <Alert
          surface="primary"
          loading
          title="Moving to the current version"
          description={`${
            scheduled > 0 && moved > 0
              ? `${subscriptions(scheduled)} scheduled and credits moved for ${customers(moved)} so far.`
              : scheduled > 0
                ? `${subscriptions(scheduled)} scheduled so far.`
                : moved > 0
                  ? `Credits moved for ${customers(moved)} so far.`
                  : 'Getting started.'
          } You can leave this page.`}
        />
      )
    }
    case 'stalled':
      return (
        <Alert
          variant="warning"
          surface="primary"
          title="Moving to the current version has stalled"
          description={
            view.migration.subscriptions_count > 0
              ? `${subscriptions(view.migration.subscriptions_count)} already scheduled will still switch. Contact support and we'll move the rest.`
              : "Contact support and we'll move the rest."
          }
          actions={[
            {
              text: 'Contact support',
              onClick: () => window.open('mailto:support@polar.sh'),
            },
          ]}
        />
      )
    case 'done': {
      const scheduled = view.migration.subscriptions_count
      const moved = view.migration.customers_count
      const credits = moved > 0 ? ` Credits moved for ${customers(moved)}.` : ''
      if (view.leftover > 0) {
        return (
          <Alert
            variant="warning"
            surface="primary"
            title={`${count(scheduled)} of ${subscriptions(scheduled + view.leftover)} will switch to the current version`}
            description={`${count(view.leftover)} changed while we were moving them, so they're still on an older version.${credits}`}
            onDismiss={onDismiss}
            actions={[{ text: 'Move the rest', onClick: onMigrate }]}
          />
        )
      }
      return (
        <Alert
          variant="success"
          surface="primary"
          title={
            scheduled > 0
              ? `${subscriptions(scheduled)} will switch to the current version`
              : moved > 0
                ? `Credits moved for ${customers(moved)}`
                : 'Nothing needed moving'
          }
          description={
            scheduled > 0
              ? `Each one switches at its next renewal, listed as a scheduled update.${credits}`
              : moved > 0
                ? "Their unused credits are now on the current version's meters."
                : 'No customer had unused credits left on older meters.'
          }
          onDismiss={onDismiss}
        />
      )
    }
  }
}

const useNow = (enabled: boolean) => {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!enabled) return
    const id = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(id)
  }, [enabled])
  return now
}

// On the live version: who is still on older versions, the way to move them,
// and the migration's progress while this page watches it run.
export const CatalogMigrationBanner = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const { isShown, show, hide } = useModal()
  const canMigrate = useHasPermission(organization.id, 'sales:manage')
  const { data: latest } = useLatestCatalogMigration(organization.id)
  const running = latest?.status === 'running'
  const { data: preview } = useCatalogMigrationPreview(
    organization.id,
    canMigrate && latest !== undefined && !running,
  )
  const start = useStartCatalogMigration(organization.id)
  const now = useNow(running)
  const [watchedId, setWatchedId] = useState<string | null>(null)
  if (latest?.status === 'running' && watchedId !== latest.id) {
    setWatchedId(latest.id)
  }
  const view = catalogMigrationView({
    latest,
    preview,
    watched: latest && latest.id === watchedId ? latest : null,
    now,
  })
  const staying = preview
    ? preview.canceling_subscriptions_count +
      preview.changing_subscriptions_count
    : 0

  const onConfirm = async () => {
    const { error } = await start.mutateAsync()
    if (error) {
      toast({
        title: "Couldn't start moving to the current version",
        description: extractApiErrorMessage(error),
      })
    }
  }

  return (
    <>
      <CatalogMigrationStatus
        view={view}
        onMigrate={show}
        onDismiss={() => setWatchedId(null)}
      />
      {preview ? (
        <ConfirmModal
          isShown={isShown}
          hide={hide}
          onConfirm={onConfirm}
          title={
            preview.subscriptions_count > 0
              ? `Move ${subscriptions(preview.subscriptions_count)} to the current version?`
              : 'Move credits to the current version?'
          }
          description={[
            preview.subscriptions_count > 0 &&
              'Each subscription switches at its next renewal and is billed its current price from then on. Its unused credits carry over then.',
            preview.customers_count > 0 &&
              'Credits customers have on older meters without a subscription, such as one-time packs, move right away.',
            preview.subscriptions_count > 0 &&
              "We don't email your customers, so let them know first if their price changes.",
          ]
            .filter(Boolean)
            .join(' ')}
          body={
            staying > 0 ? (
              <Text color="muted">
                {staying === 1
                  ? '1 subscription is canceling or has another change scheduled, so it stays as it is.'
                  : `${count(staying)} subscriptions are canceling or have another change scheduled, so they stay as they are.`}
              </Text>
            ) : undefined
          }
        />
      ) : null}
    </>
  )
}
