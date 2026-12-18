import { useDiscounts, useMetrics } from '@/hooks/queries'
import { useSelectedProducts } from '@/hooks/queries/products'
import {
  type ChartRange,
  getChartRangeParams,
  getFormattedMetricValue,
} from '@/utils/metrics'
import { isMeteredPrice, type MeteredPrice } from '@/utils/product'
import { schemas } from '@polar-sh/client'
import { useMountTime } from '@polar-sh/ui/hooks/useMountTime'

type Organization = schemas['Organization']
type Product = schemas['Product']

export interface ProductPageProps {
  organization: Organization
  product: Product
}

const managedAsCode = (organization: Organization) =>
  organization.feature_settings?.config_as_code_enabled ?? false

const productFilter = (organization: Organization, product: Product) =>
  managedAsCode(organization) && product.external_id
    ? { external_product_id: [product.external_id] }
    : { product_id: [product.id] }

export const useProductMetrics = (
  organization: Organization,
  product: Product,
  range: ChartRange = 'all_time',
) => {
  const externalId = managedAsCode(organization) ? product.external_id : null
  const [startDate, endDate, interval] = getChartRangeParams(
    range,
    externalId ? organization.created_at : product.created_at,
  )
  const query = useMetrics({
    organization_id: organization.id,
    ...productFilter(organization, product),
    startDate,
    endDate,
    interval,
    metrics: product.is_recurring
      ? [
          'monthly_recurring_revenue',
          'committed_monthly_recurring_revenue',
          'active_subscriptions',
          'new_subscriptions',
          'renewed_subscriptions',
          'new_subscriptions_revenue',
          'renewed_subscriptions_revenue',
          'revenue',
          'orders',
          'average_order_value',
          'cumulative_revenue',
        ]
      : [
          'one_time_products',
          'one_time_products_revenue',
          'average_order_value',
          'cumulative_revenue',
        ],
  })
  return { ...query, interval }
}

export const useApplicableDiscounts = (
  organization: Organization,
  product: Product,
) => {
  const { data, isLoading } = useDiscounts(organization.id, { limit: 100 })
  const { data: versions } = useSelectedProducts(
    {
      organization_id: organization.id,
      external_id:
        managedAsCode(organization) && product.external_id
          ? [product.external_id]
          : [],
    },
    { includeArchived: true, includeAllVersions: true },
  )
  const versionIds = new Set([product, ...(versions ?? [])].map(({ id }) => id))
  const discounts = (data?.items ?? []).filter(
    (discount) =>
      discount.products.length === 0 ||
      discount.products.some(({ id }) => versionIds.has(id)),
  )
  return { discounts, isLoading }
}

export const getMeteredPrices = (
  organization: Organization,
  product: Product,
) =>
  product.prices.filter(
    (price): price is MeteredPrice =>
      price.price_currency === organization.default_presentment_currency &&
      isMeteredPrice(price),
  )

export const billingLabel = ({
  recurring_interval: interval,
  recurring_interval_count: count,
}: Product) =>
  !interval
    ? 'One-time'
    : count && count > 1
      ? `Every ${count} ${interval}s`
      : { day: 'Daily', week: 'Weekly', month: 'Monthly', year: 'Yearly' }[
          interval
        ]

export const trialLabel = ({
  trial_interval: interval,
  trial_interval_count: count,
}: Product) =>
  interval && count ? `${count} ${interval}${count > 1 ? 's' : ''}` : null

export const salesHref = (
  organization: Organization,
  product: Product,
  path: 'sales' | 'sales/subscriptions',
) =>
  managedAsCode(organization) && product.external_id
    ? `/dashboard/${organization.slug}/${path}?external_product_id=${encodeURIComponent(product.external_id)}`
    : `/dashboard/${organization.slug}/${path}?product_id=${product.id}`

export const useProductStats = (
  organization: Organization,
  product: Product,
) => {
  const { data } = useProductMetrics(organization, product)
  const today = useMountTime()
  const { data: todayData } = useMetrics(
    {
      organization_id: organization.id,
      ...productFilter(organization, product),
      startDate: today,
      endDate: today,
      interval: 'day',
      metrics: ['revenue'],
    },
    !product.is_recurring,
  )
  const stat = (
    label: string,
    metric: schemas['Metric'] | null | undefined,
    value: number | null | undefined,
  ) => ({
    label,
    value:
      metric && value != null ? getFormattedMetricValue(metric, value) : '—',
  })
  return [
    ...(product.is_recurring
      ? [
          stat(
            'Active subscriptions',
            data?.metrics.active_subscriptions,
            data?.totals.active_subscriptions,
          ),
          stat(
            'Monthly recurring revenue',
            data?.metrics.monthly_recurring_revenue,
            data?.totals.monthly_recurring_revenue,
          ),
        ]
      : [
          stat(
            'Sales',
            data?.metrics.one_time_products,
            data?.totals.one_time_products,
          ),
          stat(
            "Today's revenue",
            todayData?.metrics.revenue,
            todayData?.periods.at(-1)?.revenue,
          ),
        ]),
    stat(
      'Revenue',
      data?.metrics.cumulative_revenue,
      data?.periods.at(-1)?.cumulative_revenue,
    ),
  ]
}
