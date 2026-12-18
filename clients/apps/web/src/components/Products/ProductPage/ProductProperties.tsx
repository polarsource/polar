import { benefitsDisplayNames } from '@/components/Benefit/utils'
import { DiscountEntityLink } from '@/components/Discounts/DiscountEntityLink'
import { CopyButton } from '@/components/Events/CopyButton'
import { Field } from '@/components/Events/EventDetailField'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { PanelSection } from '@/components/Meter/PanelSection'
import { renderMeteredPrice } from '@/components/Products/ProductPriceLabel'
import {
  ProductVersionEntityLink,
  showsProductVersion,
} from '@/components/Products/ProductVersion'
import { EntityLink } from '@/components/Shared/EntityLink'
import { getDiscountDisplay } from '@/utils/discount'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { type ReactNode } from 'react'
import { ProductPrice } from './ProductHeader'
import {
  billingLabel,
  getMeteredPrices,
  type ProductPageProps,
  trialLabel,
  useApplicableDiscounts,
} from './productData'

const capitalize = (value: string) => value[0].toUpperCase() + value.slice(1)

const Line = ({
  children,
  aside,
}: {
  children: ReactNode
  aside: ReactNode
}) => (
  <Box alignItems="center" justifyContent="between" gap="m" minWidth={0}>
    <Box minWidth={0}>{children}</Box>
    <Box flexShrink={0}>
      <Text color="muted" tabularNums>
        {aside}
      </Text>
    </Box>
  </Box>
)

const Discounts = ({ organization, product }: ProductPageProps) => {
  const { discounts, isLoading } = useApplicableDiscounts(organization, product)
  if (isLoading) return <Text color="muted">—</Text>
  if (discounts.length === 0) return <Text color="muted">None apply.</Text>
  return (
    <Box flexDirection="column" rowGap="xs">
      {discounts.map((discount) => (
        <Line key={discount.id} aside={getDiscountDisplay(discount)}>
          <DiscountEntityLink organization={organization} discount={discount} />
        </Line>
      ))}
    </Box>
  )
}

export const ProductProperties = ({
  organization,
  product,
}: ProductPageProps) => {
  const trial = trialLabel(product)
  const meteredPrices = getMeteredPrices(organization, product)
  return (
    <Box flexDirection="column">
      <Box
        alignItems="center"
        justifyContent="between"
        paddingLeft="l"
        paddingRight="m"
        paddingTop="m"
      >
        <Text variant="body">Details</Text>
        <CopyButton value={product.id} label="Copy product ID" />
      </Box>
      <Box flexDirection="column" paddingHorizontal="l" paddingVertical="m">
        <Field label="Price">
          <Text truncate>
            <ProductPrice organization={organization} product={product} />
          </Text>
        </Field>
        <Field label="Billing">
          <Text>{billingLabel(product)}</Text>
        </Field>
        {trial && (
          <Field label="Trial">
            <Text>{trial}</Text>
          </Field>
        )}
        <Field label="Visibility">
          <Text>{capitalize(product.visibility)}</Text>
        </Field>
        {showsProductVersion(organization) && (
          <Field label="Version">
            <ProductVersionEntityLink
              organization={organization}
              product={product}
            />
          </Field>
        )}
        <Field label="Created">
          <EventTimestamp timestamp={product.created_at} />
        </Field>
        <Field label="Product ID" copyValue={product.id}>
          <Text monospace truncate>
            {product.id}
          </Text>
        </Field>
        {product.external_id && (
          <Field label="External ID" copyValue={product.external_id}>
            <Text monospace truncate>
              {product.external_id}
            </Text>
          </Field>
        )}
      </Box>
      <PanelSection title="Benefits">
        {product.benefits.length === 0 ? (
          <Text color="muted">None granted.</Text>
        ) : (
          <Box flexDirection="column" rowGap="xs">
            {product.benefits.map((benefit) => (
              <Line key={benefit.id} aside={benefitsDisplayNames[benefit.type]}>
                <EntityLink
                  kind="benefit"
                  href={`/dashboard/${organization.slug}/products/benefits/${benefit.id}`}
                >
                  {benefit.description}
                </EntityLink>
              </Line>
            ))}
          </Box>
        )}
      </PanelSection>
      {meteredPrices.length > 0 && (
        <PanelSection title="Meters">
          <Box flexDirection="column" rowGap="xs">
            {meteredPrices.map((price) => (
              <Line key={price.id} aside={renderMeteredPrice(price)}>
                <EntityLink
                  kind="meter"
                  href={`/dashboard/${organization.slug}/products/meters/${price.meter.id}`}
                >
                  {price.meter.name}
                </EntityLink>
              </Line>
            ))}
          </Box>
        </PanelSection>
      )}
      {!product.is_archived && (
        <PanelSection title="Discounts">
          <Discounts organization={organization} product={product} />
        </PanelSection>
      )}
      {product.attached_custom_fields.length > 0 && (
        <PanelSection title="Checkout fields">
          <Box flexDirection="column" rowGap="s">
            {product.attached_custom_fields.map(
              ({ custom_field, required }) => (
                <Line
                  key={custom_field.id}
                  aside={required ? 'Required' : 'Optional'}
                >
                  <Text truncate>{custom_field.name}</Text>
                </Line>
              ),
            )}
          </Box>
        </PanelSection>
      )}
    </Box>
  )
}
