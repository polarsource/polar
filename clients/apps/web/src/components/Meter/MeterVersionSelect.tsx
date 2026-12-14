import { hasCatalogVersioning } from '@/utils/catalog'
import { CatalogVersionSelect } from '@/components/Products/CatalogVersionSelect'
import { useMeters } from '@/hooks/queries/meters'
import { schemas } from '@polar-sh/client'

export const MeterVersionSelect = ({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) => {
  const versioned = hasCatalogVersioning(organization)
  const { data: versions } = useMeters(
    versioned && meter.external_id ? organization.id : undefined,
    {
      external_id: meter.external_id ?? undefined,
      catalog_status: ['live', 'archived', 'draft'],
      limit: 100,
    },
  )

  return (
    <CatalogVersionSelect
      organization={organization}
      versions={versions?.items}
      selectedId={meter.id}
      basePath={`/dashboard/${organization.slug}/products/meters`}
      iconOnly
    />
  )
}
