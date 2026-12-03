'use client'

import { CatalogMigrationBanner } from '@/components/Products/CatalogMigrationBanner'
import { PublishDraftButton } from '@/components/Products/PublishDraftButton'
import { DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD } from '@/components/Settings/OrganizationSubscriptionSettings'
import { useCatalog, useCatalogConfig } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { notFound } from 'next/navigation'
import {
  customerEmailSettings,
  customerPortalSettings,
  settingsFields,
} from './format'
import { SettingsChanges, type SettingChange } from './SettingsChanges'
import { VersionDiff } from './VersionDiff'
import { VersionProperties } from './VersionProperties'
import { VersionTitle } from './VersionTitle'
import { VersionsPageFrame } from '../VersionsPageFrame'

type Organization = schemas['Organization']

export default function VersionPage({
  organization,
  catalogId,
}: {
  organization: Organization
  catalogId: string
}) {
  const { data: catalog, error } = useCatalog(catalogId)
  const { data: parent } = useCatalog(catalog?.parent_id)
  const { data: exported } = useCatalogConfig(organization.id, catalog?.id)
  const { data: parentExported } = useCatalogConfig(
    organization.id,
    catalog?.parent_id,
  )

  if (error || (catalog && catalog.organization_id !== organization.id)) {
    notFound()
  }
  if (!catalog) {
    return null
  }

  const settings: Record<string, string> | undefined =
    exported && settingsFields(exported.config.settings)
  const settingsBefore: Record<string, string> | undefined =
    catalog.status === 'draft'
      ? settingsFields({
          payments: {
            currency: organization.default_presentment_currency,
            tax: organization.default_tax_behavior,
          },
          subscriptions: {
            trial_ended_reactivation_period:
              DEFAULT_TRIAL_ENDED_REACTIVATION_PERIOD,
            ...organization.subscription_settings,
          },
          customer_portal: customerPortalSettings(
            organization.customer_portal_settings,
          ),
          customer_notifications: customerEmailSettings(
            organization.customer_email_settings,
          ),
        })
      : undefined
  const settingsChanges: SettingChange[] =
    settings && settingsBefore
      ? Object.entries(settings)
          .filter(([field, value]) => settingsBefore[field] !== value)
          .map(([field, after]) => ({
            field,
            before: settingsBefore[field],
            after,
          }))
      : []
  const diffReady = exported && (!catalog.parent_id || parentExported)
  // Removed items link to their copy in the parent version
  const catalogs = parent ? [parent, catalog] : [catalog]
  const productIds = new Map(
    catalogs.flatMap(({ products }) =>
      products.map((row) => [row.external_id, row.product_id]),
    ),
  )
  const benefitIds = new Map(
    catalogs.flatMap(({ benefits }) =>
      benefits.map((row) => [row.external_id, row.benefit_id]),
    ),
  )
  const meterIds = new Map(
    catalogs.flatMap(({ meters }) =>
      meters.map((row) => [row.external_id, row.meter_id]),
    ),
  )

  return (
    <VersionsPageFrame
      organization={organization}
      title={<VersionTitle catalog={catalog} />}
      actions={
        catalog.status === 'draft' ? (
          <PublishDraftButton
            organizationId={organization.id}
            catalogId={catalog.id}
          />
        ) : null
      }
    >
      <Box flexDirection="column" rowGap="2xl">
        {catalog.status === 'live' ? (
          <CatalogMigrationBanner
            organization={organization}
            catalog={catalog}
          />
        ) : null}
        {settingsChanges.length ? (
          <SettingsChanges changes={settingsChanges} />
        ) : null}
        {diffReady ? (
          <VersionDiff
            config={exported.config}
            parentConfig={parentExported?.config}
            organization={organization}
            productIds={productIds}
            benefitIds={benefitIds}
            meterIds={meterIds}
          />
        ) : null}
        {/* Wide screens show these in a panel of their own beside the page. */}
        <div className="2xl:hidden">
          <Box
            flexDirection="column"
            borderRadius="l"
            borderWidth={1}
            borderStyle="solid"
            borderColor="border-primary"
          >
            <VersionProperties
              organization={organization}
              catalog={catalog}
              parent={parent}
              settings={exported?.config.settings}
            />
          </Box>
        </div>
      </Box>
    </VersionsPageFrame>
  )
}
