'use client'

import { Field } from '@/components/Events/EventDetailField'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { PanelLine, PanelSection } from '@/components/Shared/PanelSection'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import {
  ProductVersionEntityLink,
  showsProductVersion,
} from '@/components/Products/ProductVersion'
import { PopupSideProvider } from '@/components/Shared/PopupSide'
import { useProducts } from '@/hooks/queries/products'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  DiscordCells,
  GitHubRepositoryCells,
  LicenseKeysCells,
  MeterCreditCells,
  SlackSharedChannelCells,
} from './BenefitDetailCells'
import { benefitsDisplayNames } from './utils'

export interface BenefitProps {
  organization: schemas['Organization']
  benefit: schemas['Benefit']
}

const PRODUCTS_SHOWN = 20

const useBenefitProducts = ({ organization, benefit }: BenefitProps) =>
  useProducts(organization.id, {
    benefit_id: benefit.id,
    is_archived: null,
    ...(!benefit.is_current &&
      benefit.catalog_id !== null && {
        catalog_id: benefit.catalog_id,
        catalog_status: null,
      }),
    sorting: ['name'],
    limit: PRODUCTS_SHOWN,
  })

const getConfiguration = ({ organization, benefit }: BenefitProps) => {
  switch (benefit.type) {
    case 'discord':
      return <DiscordCells benefit={benefit} />
    case 'github_repository':
      return <GitHubRepositoryCells benefit={benefit} />
    case 'license_keys':
      return <LicenseKeysCells benefit={benefit} />
    case 'meter_credit':
      return <MeterCreditCells benefit={benefit} organization={organization} />
    case 'slack_shared_channel':
      return <SlackSharedChannelCells benefit={benefit} />
    case 'custom':
    case 'downloadables':
    case 'feature_flag':
      return null
    default:
      benefit satisfies never
      return null
  }
}

const getProse = (benefit: schemas['Benefit']) => {
  switch (benefit.type) {
    case 'custom':
      return { title: 'Private note', text: benefit.properties.note }
    case 'slack_shared_channel':
      return {
        title: 'Welcome message',
        text: benefit.properties.welcome_message,
      }
    default:
      return null
  }
}

const Products = (props: BenefitProps) => {
  const { data, isLoading, isError } = useBenefitProducts(props)
  const products = data?.items ?? []
  const more = (data?.pagination.total_count ?? 0) - products.length
  if (isLoading) return <Text color="muted">—</Text>
  if (isError) return <Text color="muted">Failed to load.</Text>
  if (products.length === 0) return <Text color="muted">None grant it.</Text>
  return (
    <Box flexDirection="column" rowGap="xs">
      {products.map((product) => (
        <PanelLine
          key={product.id}
          aside={product.is_archived ? 'Archived' : null}
        >
          <ProductEntityLink
            organization={props.organization}
            product={product}
          />
        </PanelLine>
      ))}
      {more > 0 && (
        <Text color="muted">and {more.toLocaleString('en-US')} more</Text>
      )}
    </Box>
  )
}

export const BenefitProperties = ({ organization, benefit }: BenefitProps) => {
  const configuration = getConfiguration({ organization, benefit })
  const prose = getProse(benefit)
  const metadata = Object.entries(benefit.metadata)
  return (
    <Box flexDirection="column">
      <Box paddingHorizontal="l" paddingTop="m">
        <Text variant="body">Details</Text>
      </Box>
      <Box flexDirection="column" paddingHorizontal="l" paddingVertical="m">
        <Field label="Type">
          <Text truncate>{benefitsDisplayNames[benefit.type]}</Text>
        </Field>
        <Field label="Visibility">
          <Text>{benefit.visibility === 'public' ? 'Public' : 'Private'}</Text>
        </Field>
        {showsProductVersion(organization) && (
          <Field label="Version">
            <ProductVersionEntityLink
              organization={organization}
              product={benefit}
            />
          </Field>
        )}
        <Field label="Created">
          <EventTimestamp timestamp={benefit.created_at} />
        </Field>
        <Field label="Benefit ID" copyValue={benefit.id}>
          <Text monospace truncate>
            {benefit.id}
          </Text>
        </Field>
        {benefit.external_id && (
          <Field label="External ID" copyValue={benefit.external_id}>
            <Text monospace truncate>
              {benefit.external_id}
            </Text>
          </Field>
        )}
      </Box>
      {configuration && (
        <PanelSection title="Configuration">
          <Box flexDirection="column">{configuration}</Box>
        </PanelSection>
      )}
      {prose && (
        <PanelSection title={prose.title}>
          {prose.text ? (
            <div className="whitespace-pre-wrap">
              <Text>{prose.text}</Text>
            </div>
          ) : (
            <Text color="muted">None set.</Text>
          )}
        </PanelSection>
      )}
      <PanelSection title="Products">
        <Products organization={organization} benefit={benefit} />
      </PanelSection>
      <PanelSection title="Metadata">
        {metadata.length === 0 ? (
          <Box
            alignItems="center"
            justifyContent="center"
            borderRadius="m"
            borderWidth={1}
            borderStyle="dashed"
            borderColor="border-primary"
            padding="l"
          >
            <Text variant="caption" color="muted">
              No metadata added
            </Text>
          </Box>
        ) : (
          <Box flexDirection="column" rowGap="xs">
            {metadata.map(([key, value]) => (
              <PanelLine key={key} aside={String(value)}>
                <Text monospace truncate>
                  {key}
                </Text>
              </PanelLine>
            ))}
          </Box>
        )}
      </PanelSection>
    </Box>
  )
}

export const BenefitPropertiesPanel = (props: BenefitProps) => (
  <aside className="dark:bg-polar-900 dark:border-polar-800 hidden w-[320px] shrink-0 flex-col overflow-y-auto rounded-2xl border border-gray-200 bg-white shadow-xs 2xl:flex">
    <PopupSideProvider side="left">
      <BenefitProperties {...props} />
    </PopupSideProvider>
  </aside>
)
