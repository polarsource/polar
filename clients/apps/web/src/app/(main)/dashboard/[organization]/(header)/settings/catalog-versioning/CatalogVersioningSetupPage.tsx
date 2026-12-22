'use client'

import AccessRestricted from '@/components/Finance/AccessRestricted'
import { DashboardBody } from '@/components/Layout/DashboardLayout'
import { formatRecurringSchedule } from '@/components/Subscriptions/SubscriptionDetailsGrid'
import { useHasPermission } from '@/hooks/permissions'
import {
  useCatalogSetupResources,
  useLiveCatalog,
} from '@/hooks/queries/catalogs'
import { CatalogKeyRow } from '@/utils/catalogKeys'
import { schemas } from '@polar-sh/client'
import { Alert, Spinner } from '@polar-sh/orbit'
import { SetupForm } from './SetupForm'

type Resources = NonNullable<
  ReturnType<typeof useCatalogSetupResources>['data']
>

const toRows = ({ meters, benefits, products }: Resources): CatalogKeyRow[] => [
  ...meters.map((meter) => ({
    resource: 'meter' as const,
    id: meter.id,
    name: meter.name,
    externalId: meter.external_id,
  })),
  ...benefits.map((benefit) => ({
    resource: 'benefit' as const,
    id: benefit.id,
    name: benefit.description,
    externalId: benefit.external_id,
  })),
  ...products.map((product) => ({
    resource: 'product' as const,
    id: product.id,
    name: product.name,
    detail: product.recurring_interval
      ? formatRecurringSchedule(
          product.recurring_interval,
          product.recurring_interval_count,
        )
      : 'One-time',
    externalId: product.external_id,
  })),
]

export default function CatalogVersioningSetupPage({
  organization,
}: {
  organization: schemas['Organization']
}) {
  const canManage = useHasPermission(organization.id, 'organization:manage')
  const liveCatalog = useLiveCatalog(organization.id, canManage)
  const resources = useCatalogSetupResources(
    organization.id,
    canManage && liveCatalog.data === null,
  )

  return (
    <DashboardBody
      wrapperClassName="max-w-(--breakpoint-md)!"
      title="Set up catalog versioning"
    >
      {!canManage ? (
        <AccessRestricted message="You don't have permission to set up catalog versioning for this organization." />
      ) : liveCatalog.data ? (
        <Alert
          variant="success"
          title="Catalog versioning is set up"
          description="Changes to products, benefits and meters are now saved to a draft."
        />
      ) : liveCatalog.isError || resources.isError ? (
        <Alert
          variant="danger"
          title="Couldn't load your catalog"
          description="Reload the page to try again."
        />
      ) : liveCatalog.isLoading || !resources.data ? (
        <Spinner />
      ) : (
        <SetupForm organization={organization} rows={toRows(resources.data)} />
      )}
    </DashboardBody>
  )
}
