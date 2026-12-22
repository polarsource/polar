import { PopupSideProvider } from '@/components/Shared/PopupSide'
import { Subnav, SubnavItem } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { DashboardBody } from '../../Layout/DashboardLayout'
import { ProductHeader } from './ProductHeader'
import { ProductMetricsView } from './ProductMetricsView'
import { ProductOrders } from './ProductOrders'
import { type ProductPageProps, useProductMetrics } from './productData'
import { ProductProperties } from './ProductProperties'
import { ProductStats } from './ProductStats'
import { ProductSubscriptions } from './ProductSubscriptions'
import { ProductVersionBanner } from './ProductVersionBanner'

const TABS = ['Overview', 'Metrics'] as const

const Metrics = ({ organization, product }: ProductPageProps) => {
  const { data, isLoading, interval } = useProductMetrics(organization, product)
  return (
    <ProductMetricsView
      data={data}
      interval={interval}
      loading={isLoading}
      product={product}
    />
  )
}

export const ProductPage = ({ organization, product }: ProductPageProps) => {
  const [tab, setTab] = useState<(typeof TABS)[number]>('Overview')
  const properties = (
    <ProductProperties organization={organization} product={product} />
  )
  return (
    <DashboardBody
      title={null}
      detailView={
        <aside className="dark:bg-polar-900 dark:border-polar-800 hidden w-[360px] shrink-0 flex-col overflow-y-auto rounded-2xl border border-gray-200 bg-white shadow-xs 2xl:flex">
          <PopupSideProvider side="left">{properties}</PopupSideProvider>
        </aside>
      }
    >
      <Box flexDirection="column" width="100%" paddingBottom="3xl">
        <ProductHeader organization={organization} product={product} />
        <Box flexDirection="column" rowGap="xl">
          <Subnav label="Product sections">
            {TABS.map((value) => (
              <SubnavItem key={value} active={tab === value}>
                <button
                  type="button"
                  className="cursor-pointer"
                  onClick={() => setTab(value)}
                >
                  {value}
                </button>
              </SubnavItem>
            ))}
          </Subnav>
          <ProductVersionBanner organization={organization} product={product} />
          {tab === 'Metrics' ? (
            <Metrics organization={organization} product={product} />
          ) : (
            <Box flexDirection="column" rowGap="3xl" paddingTop="s">
              <ProductStats organization={organization} product={product} />
              {product.is_recurring && (
                <ProductSubscriptions
                  organization={organization}
                  product={product}
                />
              )}
              <ProductOrders organization={organization} product={product} />
              <div className="2xl:hidden">
                <Box
                  flexDirection="column"
                  borderRadius="l"
                  borderWidth={1}
                  borderStyle="solid"
                  borderColor="border-primary"
                >
                  {properties}
                </Box>
              </div>
            </Box>
          )}
        </Box>
      </Box>
    </DashboardBody>
  )
}
