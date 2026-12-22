'use client'

import { useDashboardOrganization } from '@/hooks/dashboardOrganization'
import { useProduct } from '@/hooks/queries'
import { useCatalog, useCatalogMigration } from '@/hooks/queries/catalogs'
import { useClearPendingSubscriptionUpdate } from '@/hooks/queries/subscriptions'
import { schemas } from '@polar-sh/client'
import { Button, Grid, GridItem, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight as ArrowUpRightIcon, Info } from '@polar-sh/orbit/icons'
import { format } from 'date-fns'
import Link from 'next/link'
import { type ReactNode, useState } from 'react'
import { ConfirmModal } from '../Modal/ConfirmModal'
import { toast } from '../Toast/use-toast'

// Takes the size of the sentence it sits in.
const InlineLink = ({
  href,
  children,
}: {
  href: string
  children: ReactNode
}) => (
  <Link href={href}>
    <Text as="span" color="default">
      <Box as="span" display="inline-flex" alignItems="center" columnGap="xs">
        {children}
        <ArrowUpRightIcon size={14} aria-hidden />
      </Box>
    </Text>
  </Link>
)

// A version change a catalog migration scheduled, which the merchant can
// call off for this one subscription.
export const ScheduledMigrationBanner = ({
  pendingUpdate,
  subscription,
}: {
  pendingUpdate: schemas['PendingSubscriptionUpdate']
  subscription: schemas['Subscription']
}) => {
  const organization = useDashboardOrganization()
  const { data: newProduct } = useProduct(pendingUpdate.product_id ?? undefined)
  const { data: migration } = useCatalogMigration(
    pendingUpdate.catalog_migration_id,
  )
  const { data: currentVersion } = useCatalog(subscription.product.catalog_id)
  const { data: newVersion } = useCatalog(newProduct?.catalog_id ?? null)
  const clearPendingUpdate = useClearPendingSubscriptionUpdate(subscription.id)
  const [showConfirmModal, setShowConfirmModal] = useState(false)

  const versionsPath = `/dashboard/${organization.slug}/products/versions`

  return (
    <Grid
      templateColumns="auto 1fr auto"
      columnGap="m"
      rowGap="xs"
      alignItems="center"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      borderRadius="m"
      paddingVertical="l"
      paddingLeft="xl"
      paddingRight="l"
    >
      <Text as="span">
        <Box as="span" display="flex">
          <Info size={16} aria-hidden />
        </Box>
      </Text>
      <Text variant="title">
        Scheduled migration on{' '}
        {format(new Date(pendingUpdate.applies_at), 'MMM d, yyyy')}
      </Text>
      <GridItem rowSpan={2}>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => setShowConfirmModal(true)}
          loading={clearPendingUpdate.isPending}
        >
          Cancel migration
        </Button>
      </GridItem>
      {newVersion && migration && (
        <GridItem colStart={2} minWidth={0}>
          <Text color="muted" wrap="pretty">
            Moves from {currentVersion?.name ?? 'Untitled'} to{' '}
            <InlineLink href={`${versionsPath}/${newVersion.id}`}>
              {newVersion.name ?? 'Untitled'}
            </InlineLink>{' '}
            at renewal, as part of the{' '}
            <InlineLink
              href={`${versionsPath}/migrations?migration=${migration.id}`}
            >
              {format(new Date(migration.created_at), 'MMM d')} migration
            </InlineLink>
            .
          </Text>
        </GridItem>
      )}
      <ConfirmModal
        isShown={showConfirmModal}
        hide={() => setShowConfirmModal(false)}
        title="Cancel migration"
        description="This subscription stays on its current version at the next renewal."
        onConfirm={async () => {
          try {
            await clearPendingUpdate.mutateAsync({ scope: 'migration' })
          } catch (error) {
            toast({
              title: "Couldn't cancel the migration",
              description: (error as Error).message,
            })
          }
        }}
      />
    </Grid>
  )
}
