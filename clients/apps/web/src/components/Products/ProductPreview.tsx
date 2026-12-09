'use client'

import ProductPriceLabel from '@/components/Products/ProductPriceLabel'
import {
  EntityPreview,
  EntityPreviewSection,
  EntityPreviewTitle,
} from '@/components/Shared/EntityPreview'
import { useProduct } from '@/hooks/queries/products'
import { useProductVersion } from './ProductVersion'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check, History } from '@polar-sh/orbit/icons'
import Link from 'next/link'

const MAX_BENEFITS = 4

const getTraits = (product: schemas['Product']) =>
  [
    product.is_recurring ? 'Subscription' : 'One-time',
    product.visibility === 'private' ? 'Private' : null,
    product.is_archived ? 'Archived' : null,
  ]
    .filter(Boolean)
    .join(' · ')

const Benefits = ({
  benefits,
}: {
  benefits: schemas['Product']['benefits']
}) => (
  <Box
    flexDirection="column"
    gap="xs"
    padding="m"
    borderTopWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  >
    {benefits.slice(0, MAX_BENEFITS).map((benefit) => (
      <Box key={benefit.id} alignItems="center" gap="s" minWidth={0}>
        <Box flexShrink={0} color="text-tertiary">
          <Check size={14} aria-hidden />
        </Box>
        <Text lineClamp={1}>{benefit.description}</Text>
      </Box>
    ))}
    {benefits.length > MAX_BENEFITS && (
      <Text color="text-secondary">{benefits.length - MAX_BENEFITS} more</Text>
    )}
  </Box>
)

const Version = ({
  organization,
  product,
}: {
  organization: schemas['Organization']
  product: schemas['Product']
}) => {
  const version = useProductVersion(organization, product)
  if (!version) return null
  return (
    <Link href={version.href}>
      <Box
        alignItems="center"
        justifyContent="between"
        gap="m"
        padding="m"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
        backgroundColor={{ hover: 'background-secondary' }}
      >
        <Box alignItems="center" gap="s" minWidth={0}>
          <Box flexShrink={0} color="text-tertiary">
            <History size={14} aria-hidden />
          </Box>
          <Text lineClamp={1}>{version.name}</Text>
        </Box>
        <Box flexShrink={0}>
          <Text color="text-secondary">{version.state}</Text>
        </Box>
      </Box>
    </Link>
  )
}

// What a product link shows while it is pointed at: its price, what kind of
// product it is, its version, and what it grants. Loaded when the card opens.
export const ProductPreview = ({
  organization,
  productId,
}: {
  organization: schemas['Organization']
  productId: string
}) => {
  const { data: product, isError } = useProduct(productId)
  return (
    <EntityPreview isLoading={!product} isError={isError}>
      {product && (
        <>
          <EntityPreviewSection>
            <EntityPreviewTitle
              title={product.name}
              aside={
                <ProductPriceLabel
                  product={product}
                  currency={organization.default_presentment_currency}
                />
              }
            />
            <Text color="text-secondary">{getTraits(product)}</Text>
          </EntityPreviewSection>
          <Version organization={organization} product={product} />
          {product.benefits.length > 0 && (
            <Benefits benefits={product.benefits} />
          )}
        </>
      )}
    </EntityPreview>
  )
}
