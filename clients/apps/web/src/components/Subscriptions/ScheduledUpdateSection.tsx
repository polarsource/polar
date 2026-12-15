'use client'

import { DetailCell, DetailGrid } from '@/components/Orders/OrderSection'
import { useProduct } from '@/hooks/queries'
import { useCatalog, useCatalogMigration } from '@/hooks/queries/catalogs'
import { useClearPendingSubscriptionUpdate } from '@/hooks/queries/subscriptions'
import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { schemas } from '@polar-sh/client'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { ArrowUpRight as ArrowUpRightIcon } from '@polar-sh/orbit/icons'
import { format } from 'date-fns'
import Link from 'next/link'
import { useState } from 'react'
import { ConfirmModal } from '../Modal/ConfirmModal'

export const ScheduledUpdateSection = ({
  pendingUpdate,
  subscription,
}: {
  pendingUpdate: schemas['PendingSubscriptionUpdate']
  subscription: schemas['Subscription']
}) => {
  const organization = useDashboardOrganization()
  const { data: newProduct } = useProduct(pendingUpdate.product_id ?? undefined)
  const clearPendingUpdate = useClearPendingSubscriptionUpdate(subscription.id)
  const [showConfirmModal, setShowConfirmModal] = useState(false)
  const currentProduct = subscription.product
  const { data: migration } = useCatalogMigration(
    pendingUpdate.catalog_migration_id,
  )
  const isVersionChange = !!pendingUpdate.catalog_migration_id
  const { data: currentVersion } = useCatalog(
    isVersionChange ? currentProduct.catalog_id : null,
  )
  const { data: newVersion } = useCatalog(
    isVersionChange ? (newProduct?.catalog_id ?? null) : null,
  )

  return (
    <Box flexDirection="column" rowGap="l">
      <Box alignItems="center" justifyContent="between" columnGap="m">
        <Text variant="heading-xxs" as="h3">
          Scheduled update
        </Text>
        <Button
          variant="secondary"
          onClick={() => setShowConfirmModal(true)}
          loading={clearPendingUpdate.isPending}
        >
          Cancel scheduled change
        </Button>
      </Box>

      <DetailGrid>
        {isVersionChange && newVersion && (
          <DetailCell
            label="New version"
            value={
              <Box flexDirection="column" rowGap="xs" minWidth={0}>
                <Link
                  href={`/dashboard/${organization.slug}/products/versions/${newVersion.id}`}
                >
                  <Box
                    as="span"
                    display="inline-flex"
                    alignItems="center"
                    columnGap="s"
                  >
                    <Text as="span" variant="body" truncate>
                      {newVersion.name ?? 'Untitled'}
                    </Text>
                    <Box as="span" display="inline-flex">
                      <ArrowUpRightIcon size={16} />
                    </Box>
                  </Box>
                </Link>
                {currentVersion && (
                  <Text color="muted" variant="caption">
                    from {currentVersion.name ?? 'Untitled'}
                  </Text>
                )}
              </Box>
            }
          />
        )}
        {newProduct && (!isVersionChange || !newProduct.catalog_id) && (
          <DetailCell
            label="New product"
            value={
              <Link
                href={`/dashboard/${organization.slug}/products/${newProduct.id}`}
              >
                <Box
                  as="span"
                  display="inline-flex"
                  alignItems="center"
                  columnGap="s"
                >
                  <Text as="span" variant="body" truncate>
                    {newProduct.name}
                  </Text>
                  <Box as="span" display="inline-flex">
                    <ArrowUpRightIcon size={16} />
                  </Box>
                </Box>
              </Link>
            }
          />
        )}
        {migration && (
          <DetailCell
            label="Scheduled by"
            value={
              <Link
                href={`/dashboard/${organization.slug}/products/versions/migrations?migration=${migration.id}`}
              >
                <Box
                  as="span"
                  display="inline-flex"
                  alignItems="center"
                  columnGap="s"
                >
                  <Text as="span" variant="body" truncate>
                    {format(new Date(migration.created_at), 'MMM d')} migration
                  </Text>
                  <Box as="span" display="inline-flex">
                    <ArrowUpRightIcon size={16} />
                  </Box>
                </Box>
              </Link>
            }
          />
        )}
        {pendingUpdate.seats !== null && (
          <DetailCell
            label="New seats"
            value={`${subscription.seats ?? 0} → ${pendingUpdate.seats}`}
          />
        )}
        <DetailCell
          label="Will be applied on"
          value={
            <Text variant="body" as="span">
              <FormattedDateTime datetime={pendingUpdate.applies_at} />
            </Text>
          }
        />
      </DetailGrid>

      <ConfirmModal
        isShown={showConfirmModal}
        hide={() => setShowConfirmModal(false)}
        title="Cancel scheduled change"
        description="The customer's subscription will remain unchanged on the next billing cycle. Are you sure you want to cancel this pending update?"
        onConfirm={() => clearPendingUpdate.mutateAsync()}
      />
    </Box>
  )
}
