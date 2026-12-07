import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { toast } from '@/components/Toast/use-toast'
import { useHasPermission } from '@/hooks/permissions'
import {
  useOutdatedCatalogSummary,
  useLatestCatalogMigration,
  useStartCatalogMigration,
} from '@/hooks/queries/catalogs'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Alert, Button, Grid, GridItem, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Info } from '@polar-sh/orbit/icons'
import { Fragment, useEffect, useState } from 'react'
import {
  type CatalogMigrationView,
  catalogMigrationView,
} from './catalogMigrationView'

const count = (n: number) => n.toLocaleString('en-US')
const subscriptions = (n: number) =>
  `${count(n)} ${n === 1 ? 'subscription' : 'subscriptions'}`
const customers = (n: number) =>
  `${count(n)} ${n === 1 ? 'customer' : 'customers'}`

// Orbit's Alert draws its actions small beneath the copy, so this keeps the
// full-size Migrate button beside it.
const IdleBanner = ({
  title,
  description,
  onMigrate,
}: {
  title: string
  description: string
  onMigrate: () => void
}) => (
  <Grid
    templateColumns={{ base: 'auto 1fr', md: 'auto 1fr auto' }}
    columnGap="m"
    rowGap="xs"
    alignItems="center"
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
    borderRadius="l"
    paddingVertical="l"
    paddingHorizontal="xl"
  >
    <Box as="span" display="flex">
      <Info size={16} aria-hidden />
    </Box>
    <Text variant="title" wrap="pretty">
      {title}
    </Text>
    <GridItem
      colStart={{ base: 2, md: 3 }}
      rowStart={{ base: 3, md: 1 }}
      rowSpan={{ base: 1, md: 2 }}
      marginTop={{ base: 'l', md: 'none' }}
    >
      <Button onClick={onMigrate}>Migrate</Button>
    </GridItem>
    <GridItem colStart={2}>
      <Text color="muted">{description}</Text>
    </GridItem>
  </Grid>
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
      return (
        <IdleBanner
          title={
            subscriptions_count > 0
              ? `${subscriptions(subscriptions_count)} ${subscriptions_count === 1 ? 'is on an older version' : 'are on older versions'}`
              : `${customers(customers_count)} ${customers_count === 1 ? 'has a meter balance' : 'have meter balances'} not tied to a subscription`
          }
          description={
            subscriptions_count > 0
              ? `${subscriptions_count === 1 ? 'It switches at its' : 'They switch at their'} next renewal once you migrate.`
              : `${customers_count === 1 ? 'It moves' : 'They move'} right away once you migrate.`
          }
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
          description={
            // Fixed-width digits, so the line holds still as the counts poll.
            <span className="tabular-nums">{`${
              scheduled > 0 && moved > 0
                ? `So far ${subscriptions(scheduled)} scheduled and meter balances moved for ${customers(moved)}.`
                : scheduled > 0
                  ? `So far ${subscriptions(scheduled)} scheduled.`
                  : moved > 0
                    ? `So far meter balances moved for ${customers(moved)}.`
                    : 'Starting…'
            } You can leave this page.`}</span>
          }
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
              ? `The ${count(view.migration.subscriptions_count)} already scheduled will still switch. Contact support to move the rest.`
              : view.migration.customers_count > 0
                ? 'Contact support to finish it.'
                : 'Nothing has moved yet. Contact support to finish it.'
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
      const { leftover, leftoverCustomers } = view
      const credits =
        moved > 0 ? ` Meter balances moved for ${customers(moved)}.` : ''
      if (leftover > 0 || leftoverCustomers > 0) {
        const stayingCredits =
          leftoverCustomers > 0
            ? ` ${customers(leftoverCustomers)} still ${leftoverCustomers === 1 ? 'has a meter balance' : 'have meter balances'} on an older version.`
            : ''
        return (
          <Alert
            variant="warning"
            surface="primary"
            title={
              leftover > 0
                ? `${count(scheduled)} of ${subscriptions(scheduled + leftover)} will switch to the current version`
                : 'Some meter balances are still on an older version'
            }
            description={`${
              leftover > 0
                ? `${count(leftover)} changed during the move and ${leftover === 1 ? 'stays' : 'stay'} on an older version.`
                : ''
            }${credits}${stayingCredits}`.trim()}
            onDismiss={onDismiss}
            actions={[{ text: 'Migrate the rest', onClick: onMigrate }]}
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
                ? `Meter balances moved for ${customers(moved)}`
                : 'Nothing to move'
          }
          description={
            scheduled > 0
              ? `Each one switches at its next renewal.${credits}`
              : moved > 0
                ? undefined
                : 'Everyone is already on the current version.'
          }
          onDismiss={onDismiss}
        />
      )
    }
  }
}

// What a migration started now would do, in the groups `polar config migrate` shows.
const CatalogMigrationPreview = ({
  preview,
}: {
  preview: schemas['CatalogOutdatedSummary']
}) => {
  const migrating = [
    preview.subscriptions_count > 0 && {
      label: 'Next renewal',
      value: `${subscriptions(preview.subscriptions_count)} will switch on ${preview.subscriptions_count === 1 ? 'its' : 'their'} next cycle`,
    },
    preview.customers_count > 0 && {
      label: 'Immediately',
      value: `${customers(preview.customers_count)} with a meter balance not tied to a subscription`,
    },
  ].filter((row) => row !== false)
  const notMigrating = [
    preview.canceling_subscriptions_count > 0 && {
      label: 'Canceling',
      value: `${subscriptions(preview.canceling_subscriptions_count)} canceling at period end`,
    },
    preview.changing_subscriptions_count > 0 && {
      label: 'Scheduled changes',
      value: `${subscriptions(preview.changing_subscriptions_count)} with scheduled changes`,
    },
  ].filter((row) => row !== false)
  const groups = [
    { title: 'Migrating', rows: migrating, muted: false },
    { title: 'Not migrating', rows: notMigrating, muted: true },
  ].filter((group) => group.rows.length > 0)
  return (
    <Box flexDirection="column" rowGap="xl">
      <Grid templateColumns="max-content 1fr" columnGap="2xl" rowGap="s">
        {groups.map((group, index) => (
          <Fragment key={group.title}>
            <GridItem colSpan={2} paddingTop={index > 0 ? 'l' : 'none'}>
              <Text variant="label">{group.title}</Text>
            </GridItem>
            {group.rows.map((row) => (
              <Fragment key={row.label}>
                <Text color="muted">{row.label}</Text>
                <Text color={group.muted ? 'muted' : 'default'}>
                  {row.value}
                </Text>
              </Fragment>
            ))}
          </Fragment>
        ))}
      </Grid>
      {preview.subscriptions_count > 0 ? (
        <Alert title="Customers aren't emailed, so let them know first if their price changes." />
      ) : null}
    </Box>
  )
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
  const { data: preview } = useOutdatedCatalogSummary(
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
          headerTitle="Migrate"
          title="Migrate customers to the current version?"
          body={<CatalogMigrationPreview preview={preview} />}
          confirmText="Start migration"
        />
      ) : null}
    </>
  )
}
