import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { operations, schemas, unwrap } from '@polar-sh/client'
import {
  useInfiniteQuery,
  useMutation,
  useQueries,
  useQuery,
  UseQueryResult,
} from '@tanstack/react-query'
import { defaultRetry } from './retry'

export const useMetersInfinite = (
  organizationId: string,
  parameters?: Omit<
    NonNullable<operations['meters:list']['parameters']['query']>,
    'organization_id' | 'page'
  >,
) =>
  useInfiniteQuery({
    queryKey: ['infinite', 'meters', { organizationId, parameters }],
    queryFn: async ({ pageParam }) =>
      unwrap(
        api.GET('/v1/meters/', {
          params: {
            query: {
              catalog_status: 'live',
              organization_id: organizationId,
              ...(parameters || {}),
              page: pageParam,
            },
          },
        }),
      ),
    retry: defaultRetry,
    initialPageParam: 1,
    getNextPageParam: (lastPage, _allPages, lastPageParam) => {
      if (
        lastPageParam === lastPage.pagination.max_page ||
        lastPage.items.length === 0
      ) {
        return null
      }

      return lastPageParam + 1
    },
  })

export const useMeters = (
  organizationId: string | undefined,
  parameters?: Omit<
    NonNullable<operations['meters:list']['parameters']['query']>,
    'organization_id'
  >,
) =>
  useQuery({
    queryKey: ['meters', { organizationId, parameters }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/meters/', {
          params: {
            query: {
              catalog_status: 'live',
              organization_id: organizationId,
              ...(parameters || {}),
            },
          },
        }),
      ),
    retry: defaultRetry,
    enabled: !!organizationId,
  })

export const useMeter = (
  id: string,
  options?: { initialData?: schemas['Meter']; enabled?: boolean },
) =>
  useQuery({
    queryKey: ['meters', { id }],
    queryFn: () =>
      unwrap(api.GET('/v1/meters/{id}', { params: { path: { id } } })),
    retry: defaultRetry,
    initialData: options?.initialData,
    enabled: options?.enabled ?? true,
  })

export type ParsedMeterQuantities = schemas['MeterQuantities'] & {
  quantities: {
    timestamp: Date
    quantity: number
  }[]
}

export const useMeterQuantities = (
  id: string,
  parameters?: Omit<
    NonNullable<operations['meters:quantities']['parameters']['query']>,
    'id'
  >,
): UseQueryResult<ParsedMeterQuantities, Error> => {
  const timezone = Intl.DateTimeFormat().resolvedOptions()
    .timeZone as operations['meters:quantities']['parameters']['query']['timezone']

  return useQuery({
    queryKey: [
      'meters',
      'quantities',
      {
        id,
        timezone,
        ...(parameters || {}),
      },
    ],
    queryFn: async () => {
      const { start_timestamp, end_timestamp, interval } = parameters || {}
      const result = await unwrap(
        api.GET('/v1/meters/{id}/quantities', {
          params: {
            path: { id },
            query: {
              start_timestamp: start_timestamp ?? '',
              end_timestamp: end_timestamp ?? '',
              interval: interval as schemas['TimeInterval'],
              timezone,
              ...(parameters || {}),
            },
          },
        }),
      )
      return {
        ...result,
        quantities: result.quantities.map((quantity) => ({
          ...quantity,
          timestamp: new Date(quantity.timestamp),
        })) as ParsedMeterQuantities['quantities'],
      }
    },
    retry: defaultRetry,
  })
}

export const useMultipleMeterQuantities = (
  meters: { id: string; customer_id?: string }[],
  parameters?: Omit<
    NonNullable<operations['meters:quantities']['parameters']['query']>,
    'id' | 'customer_id'
  >,
) => {
  const timezone = Intl.DateTimeFormat().resolvedOptions()
    .timeZone as operations['meters:quantities']['parameters']['query']['timezone']

  return useQueries({
    queries: meters.map(({ id, customer_id }) => ({
      queryKey: [
        'meters',
        'quantities',
        { id, timezone, customer_id, ...(parameters || {}) },
      ],
      queryFn: async (): Promise<ParsedMeterQuantities> => {
        const { start_timestamp, end_timestamp, interval } = parameters || {}
        const result = await unwrap(
          api.GET('/v1/meters/{id}/quantities', {
            params: {
              path: { id },
              query: {
                start_timestamp: start_timestamp ?? '',
                end_timestamp: end_timestamp ?? '',
                interval: interval as schemas['TimeInterval'],
                timezone,
                customer_id,
                ...(parameters || {}),
              },
            },
          }),
        )
        return {
          ...result,
          quantities: result.quantities.map((quantity) => ({
            ...quantity,
            timestamp: new Date(quantity.timestamp),
          })) as ParsedMeterQuantities['quantities'],
        }
      },
      retry: defaultRetry,
    })),
  })
}

export const useCreateMeter = (organizationId: string) =>
  useMutation({
    mutationFn: (data: schemas['MeterCreate']) =>
      api.POST('/v1/meters/', {
        body: { ...data, organization_id: organizationId },
      }),
    onSuccess: async (result) => {
      if (result.error) {
        return
      }
      const queryClient = getQueryClient()
      queryClient.invalidateQueries({
        queryKey: ['meters', { organizationId }],
      })
      queryClient.invalidateQueries({
        queryKey: ['infinite', 'meters', { organizationId }],
      })
    },
  })

export const useUpdateMeter = (id: string) =>
  useMutation({
    mutationFn: (body: schemas['MeterUpdate']) =>
      api.PATCH('/v1/meters/{id}', {
        params: { path: { id } },
        body,
      }),
    onSuccess: async (result) => {
      const { data, error } = result
      if (error) {
        return
      }
      const queryClient = getQueryClient()
      queryClient.invalidateQueries({
        queryKey: ['meters', { id }],
      })
      queryClient.invalidateQueries({
        queryKey: ['meters', 'events', { id }],
      })
      queryClient.invalidateQueries({
        queryKey: ['meters', { organizationId: data.organization_id }],
      })
      queryClient.invalidateQueries({
        queryKey: ['meters', 'quantities', { id }],
      })
      queryClient.invalidateQueries({
        queryKey: [
          'infinite',
          'meters',
          { organizationId: data.organization_id },
        ],
      })
    },
  })

export interface MeterLastEvent {
  id: string
  at: Date
}

// When each meter last received a matching event. With `pollUntilEvent`, it
// checks again every few seconds while none of the meters has one.
export const useMetersActivity = (
  ids: string[],
  { pollUntilEvent = false }: { pollUntilEvent?: boolean } = {},
) =>
  useQuery({
    queryKey: ['meters', 'activity', { ids }],
    queryFn: async () => {
      const activity = await unwrap(
        api.GET('/v1/meters/activity', { params: { query: { id: ids } } }),
      )
      return Object.fromEntries(
        activity.map(({ meter_id, last_event_id, last_event_at }) => [
          meter_id,
          last_event_id && last_event_at
            ? { id: last_event_id, at: new Date(last_event_at) }
            : null,
        ]),
      ) as Record<string, MeterLastEvent | null>
    },
    retry: defaultRetry,
    enabled: ids.length > 0,
    refetchInterval: (query) =>
      pollUntilEvent &&
      Object.values(query.state.data ?? {}).every((value) => value === null)
        ? 5_000
        : false,
  })
