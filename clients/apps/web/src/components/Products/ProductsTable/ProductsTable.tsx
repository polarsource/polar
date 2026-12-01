'use client'

import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import ProductPriceLabel from '@/components/Products/ProductPriceLabel'
import {
  CondensedTable,
  type CondensedTableColumn,
  type CondensedTableInset,
  CondensedTableHeader,
  useCondensedTable,
} from '@/components/Shared/CondensedTable'
import {
  isMeteredPrice,
  isSeatBasedPrice,
  isUnitBasedPrice,
} from '@/utils/product'
import { schemas } from '@polar-sh/client'
import { Checkbox, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useRouter } from 'next/navigation'
import { type MouseEvent } from 'react'
import { twMerge } from 'tailwind-merge'
import { ProductRowActions } from './ProductRowActions'

type Product = schemas['Product']

// How the product charges beyond a flat price, if it does.
const getPricingKinds = (product: Product): string[] => [
  ...(product.prices.some(isMeteredPrice) ? ['Metered'] : []),
  ...(product.prices.some(isSeatBasedPrice) ? ['Seats'] : []),
  ...(product.prices.some(isUnitBasedPrice) ? ['Units'] : []),
]

interface ProductsTableSelection {
  isSelected: (product: Product) => boolean
  onToggle: (product: Product, event: MouseEvent) => void
  // Boxes show on hover alone until something is picked.
  anySelected: boolean
}

const columns = (
  organization: schemas['Organization'],
  selection: ProductsTableSelection | null,
): CondensedTableColumn<Product>[] => [
  {
    id: 'name',
    header: 'Product',
    meta: { grow: 3, minWidth: 200, skeleton: [140, 180, 120, 160] },
    cell: ({ row: { original } }) => (
      <>
        {selection && (
          // In the row's gutter, taking back the cell's gap, so the names line
          // up with the page title.
          // It picks the row instead of opening it.
          <div
            className="-mr-2 -ml-8 flex w-8 shrink-0 cursor-pointer items-center justify-center"
            onClick={(event) => {
              event.stopPropagation()
              selection.onToggle(original, event)
            }}
          >
            <Checkbox
              aria-label={`Select ${original.name}`}
              checked={selection.isSelected(original)}
              className={twMerge(
                'opacity-0 transition-opacity group-hover/row:opacity-100 focus-visible:opacity-100 data-[state=checked]:opacity-100 pointer-coarse:opacity-100',
                selection.anySelected && 'opacity-100',
              )}
            />
          </div>
        )}
        <ProductEntityLink organization={organization} product={original} />
        {original.visibility === 'private' && (
          <Text color="muted">Private</Text>
        )}
        {original.is_archived && <Text color="muted">Archived</Text>}
      </>
    ),
  },
  {
    id: 'pricing',
    header: 'Pricing',
    meta: { grow: 1, minWidth: 96, skeleton: [64, 48] },
    cell: ({ row: { original } }) => (
      <Text color="muted" truncate>
        {getPricingKinds(original).join(', ') || 'Fixed'}
      </Text>
    ),
  },
  {
    id: 'price',
    header: 'Price',
    meta: { grow: 1, minWidth: 120, align: 'end', skeleton: [72, 56] },
    cell: ({ row: { original } }) => (
      <Text tabularNums wrap="nowrap">
        <ProductPriceLabel
          product={original}
          currency={organization.default_presentment_currency}
        />
      </Text>
    ),
  },
  {
    id: 'actions',
    header: '',
    meta: { width: 32, align: 'end' },
    cell: ({ row: { original } }) => (
      <ProductRowActions organization={organization} product={original} />
    ),
  },
]

// The organization's products, one line each, opening the product's page.
export const ProductsTable = ({
  organization,
  products,
  selection,
  inset = 'm',
}: {
  // How far the rows sit from the table's sides; `page` for a flush table.
  inset?: CondensedTableInset
  organization: schemas['Organization']
  products: Product[]
  // Left out where products can't be changed in bulk.
  selection: ProductsTableSelection | null
}) => {
  const router = useRouter()
  const table = useCondensedTable({
    columns: columns(organization, selection),
    rows: products,
    getRowId: (product) => product.id,
  })

  return (
    <Box flexDirection="column">
      {/* Small screens get stacked rows, which the columns don't describe. */}
      <Box display={{ base: 'none', md: 'block' }}>
        <CondensedTableHeader table={table} inset={inset} />
      </Box>
      <CondensedTable
        table={table}
        inset={inset}
        navigable={false}
        onSelect={(id) =>
          router.push(`/dashboard/${organization.slug}/products/${id}`)
        }
        renderCompact={(product) => (
          <Box justifyContent="between" alignItems="center" gap="m">
            <Box minWidth={0}>
              <Text truncate>{product.name}</Text>
            </Box>
            <Text tabularNums wrap="nowrap">
              <ProductPriceLabel
                product={product}
                currency={organization.default_presentment_currency}
              />
            </Text>
          </Box>
        )}
      />
    </Box>
  )
}
