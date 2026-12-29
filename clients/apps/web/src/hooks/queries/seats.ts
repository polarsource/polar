import { extractApiErrorMessage } from '@/utils/api/errors'
import { api } from '@/utils/client'
import { schemas, unwrap } from '@polar-sh/client'
import {
  type UseQueryResult,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { defaultRetry } from './retry'

/**
 * Dashboard hook to fetch seats for a subscription or order
 */
export const useOrganizationSeats = (parameters?: {
  subscriptionId?: string
  orderId?: string
}) =>
  useQuery({
    queryKey: ['organization_seats', parameters],
    queryFn: () =>
      unwrap(
        api.GET('/v1/customer-seats', {
          params: {
            query: {
              ...(parameters?.subscriptionId && {
                subscription_id: parameters.subscriptionId,
              }),
              ...(parameters?.orderId && { order_id: parameters.orderId }),
            },
          },
        }),
      ),
    retry: defaultRetry,
    enabled: !!parameters?.subscriptionId || !!parameters?.orderId,
  })

export const useAssignOrganizationSeat = () => {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (variables: { subscription_id: string; email: string }) =>
      api.POST('/v1/customer-seats', {
        body: { ...variables, immediate_claim: false },
      }),
    onSuccess: (result) => {
      if (result.error) {
        return
      }
      queryClient.invalidateQueries({ queryKey: ['organization_seats'] })
    },
  })
}

export const useRevokeOrganizationSeat = () => {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (seatId: string) => {
      const result = await api.DELETE('/v1/customer-seats/{seat_id}', {
        params: { path: { seat_id: seatId } },
      })
      if (result.error) {
        throw new Error(
          extractApiErrorMessage(result.error, 'Failed to revoke seat'),
        )
      }
      return result.data
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['organization_seats'] })
    },
  })
}

export const useResendOrganizationSeatInvitation = () =>
  useMutation({
    mutationFn: async (seatId: string) => {
      const result = await api.POST('/v1/customer-seats/{seat_id}/resend', {
        params: { path: { seat_id: seatId } },
      })
      if (result.error) {
        throw new Error(
          extractApiErrorMessage(result.error, 'Failed to resend invitation'),
        )
      }
      return result.data
    },
  })

// Stable reference so useQueries' combine doesn't re-run on every render.
const combineSeatsResults = (
  results: UseQueryResult<schemas['SeatsList']>[],
) => ({
  seats: results.flatMap((result) => result.data?.seats ?? []),
})

// A seat source is identified by exactly one of a subscription or an order
type SeatContainer =
  | { subscriptionId: string; orderId?: never }
  | { orderId: string; subscriptionId?: never }

/**
 * Dashboard hook to fetch and merge seats across multiple sources
 * (subscriptions and/or one-time orders).
 */
export const useMultipleCustomerSeats = (containers: SeatContainer[]) =>
  useQueries({
    queries: containers.map((container) => ({
      queryKey: ['organization_seats', container],
      queryFn: () =>
        unwrap(
          api.GET('/v1/customer-seats', {
            params: {
              query:
                container.subscriptionId !== undefined
                  ? { subscription_id: container.subscriptionId }
                  : { order_id: container.orderId },
            },
          }),
        ),
      retry: defaultRetry,
    })),
    combine: combineSeatsResults,
  })
