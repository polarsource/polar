'use client'

import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import { EntityLink } from '@/components/Shared/EntityLink'
import { useBenefits } from '@/hooks/queries/benefits'
import { useProducts } from '@/hooks/queries/products'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Plus } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { PanelSection } from '@/components/Shared/PanelSection'

// The products that bill through the meter, and the benefits that credit it.
export const MeterUsedBy = ({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) => {
  const { data: products } = useProducts(organization.id, {
    meter_id: [meter.id],
    is_archived: false,
    limit: 20,
  })
  const { data: benefits } = useBenefits(organization.id, {
    type: 'meter_credit',
    limit: 100,
  })
  const credits = (benefits?.items ?? []).filter(
    (benefit) =>
      benefit.type === 'meter_credit' &&
      benefit.properties.meter_id === meter.id,
  )
  const isLoading = !products || !benefits
  const isUnused =
    !isLoading && products.items.length === 0 && credits.length === 0

  return (
    <PanelSection title="Used by">
      {isLoading ? (
        <div className="animate-pulse">
          <Box
            height={20}
            width={140}
            borderRadius="s"
            backgroundColor="background-card"
          />
        </div>
      ) : isUnused ? (
        <Box flexDirection="column" rowGap="s" alignItems="start">
          <Text color="muted">No product bills for it yet.</Text>
          <Link
            href={`/dashboard/${organization.slug}/products/new`}
            className="dark:hover:bg-polar-800 -mx-1.5 flex items-center gap-1.5 rounded-md px-1.5 py-0.5 hover:bg-gray-100"
          >
            <Box color="text-tertiary">
              <Plus className="size-3.5" />
            </Box>
            <Text>Add to a product</Text>
          </Link>
        </Box>
      ) : (
        <Box flexDirection="column" rowGap="xs" alignItems="start">
          {products.items.map((product) => (
            <ProductEntityLink
              key={product.id}
              organization={organization}
              product={product}
            />
          ))}
          {credits.map((benefit) => (
            <EntityLink
              key={benefit.id}
              kind="benefit"
              href={`/dashboard/${organization.slug}/products/benefits/${benefit.id}`}
            >
              {benefit.description}
            </EntityLink>
          ))}
        </Box>
      )}
    </PanelSection>
  )
}
