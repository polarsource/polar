'use client'

import { CopyButton } from '@/components/Events/CopyButton'
import { Field } from '@/components/Events/EventDetailField'
import { EventEntityLink } from '@/components/Events/EventEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import {
  showsProductVersion,
  ProductVersionEntityLink,
} from '@/components/Products/ProductVersion'
import { usePopupSide } from '@/components/Shared/PopupSide'
import { type MeterLastEvent } from '@/hooks/queries/meters'
import { schemas } from '@polar-sh/client'
import { Text, Tooltip, TooltipContent, TooltipTrigger } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { formatProperty } from './MeterFilterReadOnlyConfiguration'
import {
  AGGREGATION_ICONS,
  getAggregationDescription,
  getAggregationLabel,
  getUnitDescription,
  UNIT_ICONS,
} from './meterDefinition'
import { MeterUsedBy } from './MeterUsedBy'
import { PanelSection } from './PanelSection'

const UNIT_LABELS: Record<schemas['Meter']['unit'], string> = {
  scalar: 'Units',
  token: 'Tokens',
  custom: 'Custom',
}

const OPERATOR_SYMBOLS: Record<schemas['FilterOperator'], string> = {
  eq: '=',
  ne: '≠',
  gt: '>',
  gte: '≥',
  lt: '<',
  lte: '≤',
  like: 'contains',
  not_like: 'excludes',
}

const Conditions = ({ filter }: { filter: schemas['Filter'] }) => (
  <Box flexDirection="column" rowGap="xs" alignItems="start">
    {filter.clauses.map((clause, index) => (
      <Box key={index} alignItems="center" gap="s" maxWidth="100%">
        {index > 0 && (
          <Text fontSize={1} lineHeight="snug" color="text-secondary">
            {filter.conjunction}
          </Text>
        )}
        {'property' in clause ? (
          <span className="dark:bg-polar-800 dark:border-polar-700 inline-flex min-w-0 items-center gap-1.5 rounded-md border border-gray-200 bg-gray-50 px-2 py-0.5">
            <Text
              fontFamily="mono"
              fontSize={1}
              lineHeight="snug"
              color="text-secondary"
            >
              {formatProperty(clause.property).toLowerCase()}
            </Text>
            <Text fontSize={1} lineHeight="snug" color="text-secondary">
              {OPERATOR_SYMBOLS[clause.operator]}
            </Text>
            <Text
              fontFamily="mono"
              fontSize={1}
              lineHeight="snug"
              lineClamp={1}
            >
              {String(clause.value)}
            </Text>
          </span>
        ) : (
          <div className="dark:border-polar-700 border-l border-gray-200 pl-3">
            <Conditions filter={clause} />
          </div>
        )}
      </Box>
    ))}
  </Box>
)

// The meter's settings at a glance, in the panel beside its usage.
export const MeterProperties = ({
  organization,
  meter,
  lastEvent,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
  lastEvent: MeterLastEvent | null | undefined
}) => {
  const AggregationIcon = AGGREGATION_ICONS[meter.aggregation.func]
  const UnitIcon = UNIT_ICONS[meter.unit]
  const popupSide = usePopupSide()
  const unit =
    meter.unit === 'custom' && meter.custom_label
      ? `${meter.custom_label}${meter.custom_multiplier && meter.custom_multiplier > 1 ? ` per ${meter.custom_multiplier.toLocaleString('en-US')}` : ''}`
      : UNIT_LABELS[meter.unit]

  return (
    <Box flexDirection="column">
      <Box
        alignItems="center"
        justifyContent="between"
        paddingLeft="l"
        paddingRight="m"
        paddingTop="m"
      >
        <Text fontSize={3} lineClamp={1}>
          {meter.name}
        </Text>
        <CopyButton value={meter.id} label="Copy meter ID" />
      </Box>
      <Box flexDirection="column" paddingHorizontal="l" paddingVertical="m">
        {meter.archived_at && (
          <Field label="Status">
            <Text color="text-secondary">Archived</Text>
          </Field>
        )}
        <Field label="Last event">
          {lastEvent ? (
            <EventEntityLink
              organization={organization}
              eventId={lastEvent.id}
              timestamp={lastEvent.at}
            />
          ) : (
            <Text color="text-secondary">
              {lastEvent === null ? 'Never' : '—'}
            </Text>
          )}
        </Field>
        {lastEvent && (
          <Field label="Received">
            <EventTimestamp
              timestamp={lastEvent.at.toISOString()}
              format="relative"
            />
          </Field>
        )}
        {showsProductVersion(organization) && (
          <Field label="Version">
            <ProductVersionEntityLink
              organization={organization}
              product={meter}
            />
          </Field>
        )}
        <Field label="Aggregation">
          <Tooltip>
            <TooltipTrigger asChild>
              <Box alignItems="center" gap="s" minWidth={0} tabIndex={0}>
                <Box color="text-tertiary" flexShrink={0}>
                  <AggregationIcon className="size-3.5" />
                </Box>
                <Text lineClamp={1}>
                  {getAggregationLabel(meter.aggregation)}
                </Text>
              </Box>
            </TooltipTrigger>
            <TooltipContent
              side={popupSide ?? 'bottom'}
              align="start"
              className="max-w-xs"
            >
              {getAggregationDescription(meter.aggregation)}
            </TooltipContent>
          </Tooltip>
        </Field>
        <Field label="Unit">
          <Tooltip>
            <TooltipTrigger asChild>
              <Box alignItems="center" gap="s" minWidth={0} tabIndex={0}>
                <Box color="text-tertiary" flexShrink={0}>
                  <UnitIcon className="size-3.5" />
                </Box>
                <Text lineClamp={1}>{unit}</Text>
              </Box>
            </TooltipTrigger>
            <TooltipContent
              side={popupSide ?? 'bottom'}
              align="start"
              className="max-w-xs"
            >
              {getUnitDescription(meter)}
            </TooltipContent>
          </Tooltip>
        </Field>
        <Field label="Created">
          <EventTimestamp timestamp={meter.created_at} />
        </Field>
        {meter.external_id && (
          <Field label="External ID" copyValue={meter.external_id}>
            <Text fontFamily="mono" lineClamp={1}>
              {meter.external_id}
            </Text>
          </Field>
        )}
      </Box>
      <PanelSection title="Matches">
        <Conditions filter={meter.filter} />
      </PanelSection>
      <MeterUsedBy organization={organization} meter={meter} />
    </Box>
  )
}
