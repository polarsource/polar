'use client'

import { formatDay } from '@/components/Events/timestampFormat'
import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { EntityLink } from '@/components/Shared/EntityLink'
import {
  EntityPreview,
  EntityPreviewRow,
  EntityPreviewSection,
  EntityPreviewTitle,
} from '@/components/Shared/EntityPreview'
import { isSubscriptionWindingDown } from '@/components/Subscriptions/utils'
import { toast } from '@/components/Toast/use-toast'
import { useProduct } from '@/hooks/queries'
import { useCatalog, useCatalogMigration } from '@/hooks/queries/catalogs'
import { useClearPendingSubscriptionUpdate } from '@/hooks/queries/subscriptions'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { X } from '@polar-sh/orbit/icons'
import { format } from 'date-fns'
import { useState } from 'react'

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
  const { data: newProduct } = useProduct(pendingUpdate.product_id ?? undefined)
  const { data: currentVersion } = useCatalog(subscription.product.catalog_id)
  const { data: newVersion } = useCatalog(newProduct?.catalog_id)
  const { data: migration } = useCatalogMigration(migrationId)
  const clearPendingUpdate = useClearPendingSubscriptionUpdate(subscription.id)
  const [showConfirmModal, setShowConfirmModal] = useState(false)

  const migrationHref = `/dashboard/${organization.slug}/products/versions/migrations?migration=${migrationId}`
  const newVersionName = newVersion && (newVersion.name ?? 'Untitled')

  return (
    <>
      <EntityLink
        kind="version"
        minimal
        href={migrationHref}
        secondary={newVersionName ? `to ${newVersionName}` : undefined}
        preview={
          <EntityPreview
            isLoading={!newVersion || !currentVersion || !migration}
            isError={false}
          >
            <EntityPreviewSection>
              <EntityPreviewTitle
                title={`Moves to ${newVersionName}`}
                aside={formatDay(new Date(pendingUpdate.applies_at))}
              />
            </EntityPreviewSection>
            <EntityPreviewSection divided>
              <EntityPreviewRow label="Version">
                {currentVersion?.name ?? 'Untitled'} → {newVersionName}
              </EntityPreviewRow>
              {migration && (
                <EntityPreviewRow label="Scheduled by">
                  {format(new Date(migration.created_at), 'MMM d')} migration
                </EntityPreviewRow>
              )}
            </EntityPreviewSection>
          </EntityPreview>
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
        {formatDay(new Date(pendingUpdate.applies_at))}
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
  const renews =
    (subscription.status === 'active' || subscription.status === 'trialing') &&
    !isSubscriptionWindingDown(subscription) &&
    subscription.current_period_end
  if (!renews) {
    return <Text color="muted">—</Text>
  }
  return <Text>{formatDay(new Date(renews))}</Text>
}
