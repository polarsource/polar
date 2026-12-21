import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { schemas } from '@polar-sh/client'
import { useMutation, useQuery } from '@tanstack/react-query'
import { defaultRetry } from './retry'

const queryKey = (organizationId: string) => [
  'revenueCatIntegration',
  organizationId,
]

export const useRevenueCatIntegration = (organizationId: string) =>
  useQuery({
    queryKey: queryKey(organizationId),
    queryFn: async (): Promise<schemas['RevenueCatIntegration'] | null> => {
      const { data, error, response } = await api.GET(
        '/v1/organizations/{id}/revenuecat',
        { params: { path: { id: organizationId } } },
      )
      if (response.status === 404) {
        return null
      }
      if (error) {
        throw error
      }
      return data
    },
    retry: defaultRetry,
  })

export const useConnectRevenueCat = (organizationId: string) =>
  useMutation({
    mutationFn: (body: schemas['RevenueCatIntegrationConnect']) =>
      api.PUT('/v1/organizations/{id}/revenuecat', {
        params: { path: { id: organizationId } },
        body,
      }),
    onSuccess: ({ data }) => {
      if (data) {
        getQueryClient().setQueryData(queryKey(organizationId), data)
      }
    },
  })

export const useDisconnectRevenueCat = (organizationId: string) =>
  useMutation({
    mutationFn: () =>
      api.DELETE('/v1/organizations/{id}/revenuecat', {
        params: { path: { id: organizationId } },
      }),
    onSuccess: ({ error }) => {
      if (!error) {
        getQueryClient().setQueryData(queryKey(organizationId), null)
      }
    },
  })
