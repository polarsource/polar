'use client'

import { Pagination } from '@/components/Products/Benefits/components/Pagination'
import { EmptyState } from '@/components/Shared/EmptyState'
import { LoadingBox } from '@/components/Shared/LoadingBox'
import { useDiscounts } from '@/hooks/queries'
import { useSelectedProducts } from '@/hooks/queries/products'
import { getDiscountDisplay } from '@/utils/discount'
import { schemas } from '@polar-sh/client'
import { List, ListItem, Pill, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ChevronRight, DiscountOutlined } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { useState } from 'react'

const PAGE_SIZE = 5

const getApplicableDiscounts = (
  discounts: schemas['Discount'][],
  productVersions: schemas['Product'][],
) => {
  const versionIds = new Set(productVersions.map((version) => version.id))
  return discounts.filter(
    (discount) =>
      discount.products.length === 0 ||
      discount.products.some((p) => versionIds.has(p.id)),
  )
}

export interface ProductDiscountsProps {
  organization: schemas['Organization']
  product: schemas['Product']
}

export const ProductDiscounts = ({
  organization,
  product,
}: ProductDiscountsProps) => {
  const [page, setPage] = useState(1)
  const { data: discountsData, isLoading: discountsLoading } = useDiscounts(
    organization.id,
    { limit: 100 },
  )
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  const { data: versions } = useSelectedProducts(
    {
      organization_id: organization.id,
      external_id:
        managedAsCode && product.external_id ? [product.external_id] : [],
    },
    { includeArchived: true, includeAllVersions: true },
  )
  const applicableDiscounts = getApplicableDiscounts(
    discountsData?.items ?? [],
    [product, ...(versions ?? [])],
  )

  const discountCount = applicableDiscounts.length
  const totalPages = Math.max(1, Math.ceil(discountCount / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)

  const pageStart = (currentPage - 1) * PAGE_SIZE
  const pageDiscounts = applicableDiscounts.slice(
    pageStart,
    pageStart + PAGE_SIZE,
  )

  return (
    <Box flexDirection="column" gap="xl" minWidth={0}>
      <Box flexDirection="column" gap="xs" minWidth={0}>
        <Heading level={2} size="xxs">
          Applicable Discounts
        </Heading>
        <Box alignItems="center" justifyContent="between" gap="l">
          <Text color="text-secondary">
            {discountsLoading
              ? `Discounts valid for ${product.name}`
              : `${discountCount} ${discountCount === 1 ? 'discount' : 'discounts'} valid for ${product.name}`}
          </Text>
          <Link href={`/dashboard/${organization.slug}/products/discounts`}>
            <Box
              color={{ base: 'text-secondary', hover: 'text-primary' }}
              transitionProperty="colors"
              transitionDuration="fast"
              alignItems="center"
              columnGap="xs"
              flexShrink={0}
            >
              <Text fontSize={1} lineHeight="snug" color="inherit">
                View all
              </Text>
              <ChevronRight size={14} />
            </Box>
          </Link>
        </Box>
      </Box>

      {discountsLoading ? (
        <LoadingBox height={96} borderRadius="l" />
      ) : discountCount === 0 ? (
        <EmptyState
          icon={<DiscountOutlined fontSize="medium" />}
          title="No discounts"
          description="No discounts currently apply to this product"
          fill
        />
      ) : (
        <Box flexDirection="column" gap="l">
          <List size="small">
            {pageDiscounts.map((discount) => (
              <ListItem key={discount.id} size="small">
                <Box
                  minWidth={0}
                  flexGrow={1}
                  alignItems="center"
                  columnGap="m"
                >
                  <Box
                    width={32}
                    height={32}
                    flexShrink={0}
                    alignItems="center"
                    justifyContent="center"
                    borderRadius="s"
                    backgroundColor="background-secondary"
                    color="text-secondary"
                  >
                    <DiscountOutlined fontSize="small" />
                  </Box>
                  <Box flexDirection="column" minWidth={0}>
                    <Text lineClamp={1}>{discount.name}</Text>
                    {discount.code ? (
                      <Box alignItems="center" columnGap="s">
                        <Text
                          as="span"
                          fontSize={1}
                          lineHeight="snug"
                          color="text-secondary"
                        >
                          Code:
                        </Text>
                        <Pill
                          color="gray"
                          className="shrink-0 px-2 py-0.5 font-mono text-xs leading-none"
                        >
                          {discount.code}
                        </Pill>
                      </Box>
                    ) : (
                      <Text
                        fontSize={1}
                        lineHeight="snug"
                        color="text-secondary"
                      >
                        No code
                      </Text>
                    )}
                  </Box>
                </Box>
                <Box flexShrink={0} alignItems="center">
                  <Text>{getDiscountDisplay(discount)}</Text>
                </Box>
              </ListItem>
            ))}
          </List>
          {totalPages > 1 && (
            <Box justifyContent="end">
              <Pagination
                page={currentPage}
                totalPages={totalPages}
                onPageChange={setPage}
              />
            </Box>
          )}
        </Box>
      )}
    </Box>
  )
}
