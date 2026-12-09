'use client'

import { EventEntityLink } from '@/components/Events/EventEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { useEvents } from '@/hooks/queries/events'
import useDebounce from '@/utils/useDebounce'
import { schemas } from '@polar-sh/client'
import { Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { MeterSentence } from './MeterSentence'
import { describeMeter, formatQuantity } from './meterDefinition'

const SAMPLE_SIZE = 50
const WINDOW_DAYS = 30

const isComplete = (filter: schemas['Filter']): boolean =>
  filter.clauses.length > 0 &&
  filter.clauses.every((clause) =>
    'property' in clause
      ? clause.property !== '' && String(clause.value ?? '') !== ''
      : isComplete(clause),
  )

// Read the way the meter reads it: the event's timestamp in seconds, or a
// number in its metadata. Strings aren't counted, even numeric ones.
const readProperty = (event: schemas['Event'], path: string): number | null => {
  if (path === 'timestamp') return new Date(event.timestamp).getTime() / 1000
  let value: unknown = event.metadata
  for (const part of path.replace(/^metadata\./, '').split('.')) {
    if (value === null || typeof value !== 'object') return null
    value = (value as Record<string, unknown>)[part]
  }
  return typeof value === 'number' ? value : null
}

// The aggregation over the sample, for a rough idea of what the meter would
// measure. Unique values are left out, as the sample can't stand for them.
const aggregate = (
  aggregation: schemas['Meter']['aggregation'],
  events: schemas['Event'][],
): number | null => {
  if (aggregation.func === 'count') return events.length
  if (aggregation.func === 'unique' || !('property' in aggregation)) return null
  const { property } = aggregation
  const values = events
    .map((event) => readProperty(event, property))
    .filter((value): value is number => value !== null)
  if (values.length === 0) return null
  if (aggregation.func === 'sum') return values.reduce((a, b) => a + b, 0)
  if (aggregation.func === 'max') return Math.max(...values)
  if (aggregation.func === 'min') return Math.min(...values)
  return values.reduce((a, b) => a + b, 0) / values.length
}

// What the meter would match, from the organization's recent events, as the
// definition is being written.
export const MeterPreview = ({
  organization,
  filter,
  aggregation,
}: {
  organization: schemas['Organization']
  filter: schemas['Filter']
  aggregation: schemas['Meter']['aggregation']
}) => {
  // Compared as text, as the form hands over a new object on every change.
  const filterJson = useDebounce(JSON.stringify(filter), 400)
  const debouncedFilter = JSON.parse(filterJson) as schemas['Filter']
  const complete = isComplete(debouncedFilter)
  const [since] = useState(
    () => new Date(Date.now() - WINDOW_DAYS * 24 * 60 * 60 * 1000),
  )
  const { data, isFetching, isError } = useEvents(
    organization.id,
    {
      filter: filterJson,
      start_timestamp: since.toISOString(),
      limit: SAMPLE_SIZE,
      sorting: ['-timestamp'],
    },
    complete,
  )
  const events = data?.items ?? []
  // Large organizations get a page without a count, only whether more follow.
  const pagination = data?.pagination
  const matched =
    pagination && 'total_count' in pagination
      ? pagination.total_count
      : events.length
  const hasMore =
    !!pagination && 'has_next_page' in pagination && pagination.has_next_page
  const sampleValue = aggregate(aggregation, events)
  const property = 'property' in aggregation ? aggregation.property : null
  const { matchesNoEvents } = describeMeter({ filter, aggregation })

  return (
    <Box flexDirection="column">
      <Box flexDirection="column" rowGap="s" padding="l">
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          Preview
        </Text>
        <MeterSentence meter={{ filter, aggregation }} />
      </Box>
      <Box
        flexDirection="column"
        rowGap="xs"
        padding="l"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-secondary"
      >
        {!complete ? (
          <Text color="text-secondary">
            Finish the filter to see matching events.
          </Text>
        ) : isError ? (
          <Text color="text-secondary">Matching events failed to load.</Text>
        ) : !data ? (
          <Text color="text-secondary">Looking for matching events…</Text>
        ) : (
          <>
            <Box alignItems="baseline" gap="s">
              <Heading level={6} size="xxs" fontVariantNumeric="tabular-nums">
                {matched.toLocaleString('en-US')}
                {hasMore ? '+' : ''}
              </Heading>
              <Text color="text-secondary">
                {matched === 1 ? 'event' : 'events'} in the last {WINDOW_DAYS}{' '}
                days {isFetching ? '…' : ''}
              </Text>
            </Box>
            {sampleValue !== null && aggregation.func !== 'count' && (
              <Text fontSize={1} lineHeight="snug" color="text-secondary">
                {formatQuantity(sampleValue)} across the latest{' '}
                {events.length.toLocaleString('en-US')}
              </Text>
            )}
          </>
        )}
      </Box>
      {complete && events.length > 0 && (
        <Box
          flexDirection="column"
          paddingVertical="s"
          borderTopWidth={1}
          borderStyle="solid"
          borderColor="border-secondary"
        >
          {events.slice(0, 6).map((event) => {
            const value = property ? readProperty(event, property) : null
            return (
              <Box
                key={event.id}
                alignItems="center"
                gap="m"
                paddingHorizontal="l"
                paddingVertical="xs"
              >
                <Box flexGrow={1} minWidth={0}>
                  <EventEntityLink
                    organization={organization}
                    eventId={event.id}
                    timestamp={new Date(event.timestamp)}
                    event={event}
                  />
                </Box>
                {value !== null && (
                  <Text
                    fontSize={1}
                    lineHeight="snug"
                    fontVariantNumeric="tabular-nums"
                  >
                    {formatQuantity(value)}
                  </Text>
                )}
                <EventTimestamp
                  timestamp={event.timestamp}
                  format="relative"
                  align="end"
                  muted
                />
              </Box>
            )
          })}
        </Box>
      )}
      {complete && data && matched === 0 && (
        <Box
          padding="l"
          borderTopWidth={1}
          borderStyle="solid"
          borderColor="border-secondary"
        >
          <Text fontSize={1} lineHeight="snug" color="text-secondary">
            {matchesNoEvents
              ? 'No event will ever match: each event has one name, and this filter requires several. Combine the names in a single OR group instead.'
              : 'No recent events match yet. That’s fine for a new meter: it counts events from when they arrive.'}
          </Text>
        </Box>
      )}
    </Box>
  )
}
