'use client'

import { formatDay } from '@/components/Events/timestampFormat'
import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { versionsHref } from '@/components/Layout/Dashboard/CatalogHoverCard'
import { EntityLink } from '@/components/Shared/EntityLink'
import {
  EntityPreview,
  EntityPreviewRow,
  EntityPreviewSection,
  EntityPreviewTitle,
} from '@/components/Shared/EntityPreview'
import { toast } from '@/components/Toast/use-toast'
import { useProduct } from '@/hooks/queries'
import { useCatalog, useCatalogMigration } from '@/hooks/queries/catalogs'
import { useClearPendingSubscriptionUpdate } from '@/hooks/queries/subscriptions'
import { schemas } from '@polar-sh/client'
import { StatusIcon } from '@/components/Shared/StatusIcon'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { X } from '@polar-sh/orbit/icons'
import { format } from 'date-fns'
import Link from 'next/link'
import { useState } from 'react'

const VersionLink = ({
  organization,
  catalog,
}: {
  organization: schemas['Organization']
  catalog?: schemas['Catalog']
}) =>
  catalog && (
    <Link
      href={versionsHref(organization, catalog)}
      className="hover:underline"
    >
      {catalog.name ?? 'Untitled'}
    </Link>
  )

// Rendered only once the card opens, so nothing loads until then.
const MigrationPreview = ({
  organization,
  subscription,
  pendingUpdate,
  migrationId,
}: {
  organization: schemas['Organization']
  subscription: schemas['Subscription']
  pendingUpdate: schemas['PendingSubscriptionUpdate']
  migrationId: string
}) => {
  const newProduct = useProduct(pendingUpdate.product_id ?? undefined)
  const currentVersion = useCatalog(subscription.product.catalog_id)
  const newVersion = useCatalog(newProduct.data?.catalog_id)
  const migration = useCatalogMigration(migrationId)
  const newVersionName = newVersion.data?.name ?? 'Untitled'

  return (
    <EntityPreview
      isLoading={!newVersion.data || !currentVersion.data || !migration.data}
      isError={
        newProduct.isError ||
        newVersion.isError ||
        currentVersion.isError ||
        migration.isError
      }
    >
      <EntityPreviewSection>
        <EntityPreviewTitle
          title={`Moves to ${newVersionName}`}
          aside={formatDay(new Date(pendingUpdate.applies_at))}
        />
      </EntityPreviewSection>
      <EntityPreviewSection divided>
        <EntityPreviewRow label="Version">
          <VersionLink
            organization={organization}
            catalog={currentVersion.data}
          />{' '}
          →{' '}
          <VersionLink organization={organization} catalog={newVersion.data} />
        </EntityPreviewRow>
        {migration.data && (
          <EntityPreviewRow label="Scheduled by">
            {format(new Date(migration.data.created_at), 'MMM d')} migration
          </EntityPreviewRow>
        )}
      </EntityPreviewSection>
    </EntityPreview>
  )
}

const ScheduledMigrationLink = ({
  organization,
  subscription,
  pendingUpdate,
  migrationId,
}: {
  organization: schemas['Organization']
  subscription: schemas['Subscription']
  pendingUpdate: schemas['PendingSubscriptionUpdate']
  migrationId: string
}) => {
  const clearPendingUpdate = useClearPendingSubscriptionUpdate(subscription.id)
  const [showConfirmModal, setShowConfirmModal] = useState(false)

  const migrationHref = `/dashboard/${organization.slug}/products/versions/migrations?migration=${migrationId}`

  return (
    <>
      <EntityLink
        kind="version"
        minimal
        href={migrationHref}
        preview={
          <MigrationPreview
            organization={organization}
            subscription={subscription}
            pendingUpdate={pendingUpdate}
            migrationId={migrationId}
          />
        }
        menuItems={[
          { label: 'View migration', href: migrationHref },
          {
            label: 'Cancel for this subscription',
            icon: <X />,
            onSelect: () => setShowConfirmModal(true),
          },
        ]}
      >
        <Box as="span" display="inline-flex" alignItems="center" columnGap="s">
          {formatDay(new Date(pendingUpdate.applies_at))}
          <StatusIcon shape="tilde" tone="blue" />
        </Box>
      </EntityLink>
      <ConfirmModal
        isShown={showConfirmModal}
        hide={() => setShowConfirmModal(false)}
        title="Cancel migration"
        description="This subscription stays on its current version at the next renewal."
        onConfirm={async () => {
          try {
            await clearPendingUpdate.mutateAsync()
          } catch (error) {
            toast({
              title: 'Error',
              description: (error as Error).message,
            })
          }
        }}
      />
    </>
  )
}

export const NextRenewalCell = ({
  organization,
  subscription,
}: {
  organization: schemas['Organization']
  subscription: schemas['Subscription']
}) => {
  const renews =
    ['active', 'trialing', 'past_due'].includes(subscription.status) &&
    subscription.ends_at === null &&
    !subscription.pause_at_period_end &&
    subscription.current_period_end
  if (!renews) {
    return <Text color="muted">—</Text>
  }
  const pendingUpdate = subscription.pending_update
  if (pendingUpdate?.catalog_migration_id) {
    return (
      <ScheduledMigrationLink
        organization={organization}
        subscription={subscription}
        pendingUpdate={pendingUpdate}
        migrationId={pendingUpdate.catalog_migration_id}
      />
    )
  }
  return <Text>{formatDay(new Date(renews))}</Text>
}
