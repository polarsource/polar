'use client'

import { useLiveCatalog } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { Button, Status } from '@polar-sh/orbit'
import Link from 'next/link'
import { SettingsGroupItem } from './SettingsGroup'

export const hasCatalogVersioningSetting = (
  organization: schemas['Organization'],
) =>
  !!organization.feature_settings?.catalog_versioning_enabled &&
  !organization.feature_settings.config_as_code_enabled

export default function CatalogVersioningSetting({
  organization,
  readOnly,
}: {
  organization: schemas['Organization']
  readOnly: boolean
}) {
  const liveCatalog = useLiveCatalog(organization.id, true)

  return (
    <SettingsGroupItem
      layout="inline"
      title="Catalog versioning"
      description="Save changes to products, benefits and meters to a draft and publish them as a new version."
    >
      {liveCatalog.isLoading ? null : liveCatalog.data ? (
        <Status status="Enabled" color="green" />
      ) : readOnly ? (
        <Button disabled>Set up</Button>
      ) : (
        <Link
          href={`/dashboard/${organization.slug}/settings/catalog-versioning`}
        >
          <Button>Set up</Button>
        </Link>
      )}
    </SettingsGroupItem>
  )
}
