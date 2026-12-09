'use client'

import { DetailCell, DetailGrid } from '@/components/Orders/OrderSection'
import { useProduct } from '@/hooks/queries'
import { useCatalog } from '@/hooks/queries/catalogs'
import { useClearPendingSubscriptionUpdate } from '@/hooks/queries/subscriptions'
import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { schemas } from '@polar-sh/client'
import { Button, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { ArrowUpRight as ArrowUpRightIcon } from '@polar-sh/orbit/icons'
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
  const isVersionChange =
    !!newProduct?.external_id &&
    newProduct.id !== currentProduct.id &&
    newProduct.external_id === currentProduct.external_id
  const { data: currentVersion } = useCatalog(
    isVersionChange ? currentProduct.catalog_id : null,
  )
  const { data: newVersion } = useCatalog(
    isVersionChange ? newProduct.catalog_id : null,
  )

  return (
    <Box flexDirection="column" rowGap="l">
      <Box alignItems="center" justifyContent="between" columnGap="m">
        <Heading level={3} size="xxs">
          Scheduled update
        </Heading>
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
                    <Text as="span" fontSize={3} lineClamp={1}>
                      {newVersion.name ?? 'Untitled'}
                    </Text>
                    <Box as="span" display="inline-flex">
                      <ArrowUpRightIcon size={16} />
                    </Box>
                  </Box>
                </Link>
                {currentVersion && (
                  <Text color="text-secondary" fontSize={1} lineHeight="snug">
                    from {currentVersion.name ?? 'Untitled'}
                  </Text>
                )}
              </Box>
            }
          />
        )}
        {newProduct && !isVersionChange && (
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
                  <Text as="span" fontSize={3} lineClamp={1}>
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
        {pendingUpdate.seats !== null && (
          <DetailCell
            label="New seats"
            value={`${subscription.seats ?? 0} → ${pendingUpdate.seats}`}
          />
        )}
        <DetailCell
          label="Will be applied on"
          value={
            <Text fontSize={3} textWrap="pretty" as="span">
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
