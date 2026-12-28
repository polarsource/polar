import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { operations, schemas, unwrap } from '@polar-sh/client'
import { useMutation, useQuery } from '@tanstack/react-query'
import { defaultRetry } from './retry'

export const useListWebhooksDeliveries = (
  parameters: NonNullable<
    operations['webhooks:list_webhook_deliveries']['parameters']['query']
  >,
) =>
  useQuery({
    queryKey: ['webhookDeliveries', 'list', { parameters }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/webhooks/deliveries', {
          params: {
            query: parameters,
          },
        }),
      ),
    retry: defaultRetry,
  })

export const useListWebhooksEndpoints = (variables: {
  organizationId: string
  format?: schemas['WebhookFormat'][]
  limit: number
  page: number
}) =>
  useQuery({
    queryKey: ['webhookEndpoints', 'list', { ...variables }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/webhooks/endpoints', {
          params: {
            query: {
              organization_id: variables.organizationId,
              format: variables.format,
              limit: variables.limit,
              page: variables.page,
            },
          },
        }),
      ),
    retry: defaultRetry,
  })

export const useRedeliverWebhookEvent = () =>
  useMutation({
    mutationFn: (variables: { id: string }) =>
      api.POST('/v1/webhooks/events/{id}/redeliver', {
        params: {
          path: {
            id: variables.id,
          },
        },
      }),
    onSuccess: (result) => {
      if (result.error) {
        return
      }
      getQueryClient().invalidateQueries({
        queryKey: ['webhookDeliveries', 'list'],
      })
    },
  })

export const useWebhookEndpoint = (id?: string) =>
  useQuery({
    queryKey: ['webhookEndpoint', 'id', id],
    queryFn: () =>
      unwrap(
        api.GET('/v1/webhooks/endpoints/{id}', {
          params: { path: { id: id ?? '' } },
        }),
      ),
    retry: defaultRetry,
    enabled: !!id,
  })

export const useCreateWebhookEndpoint = () =>
  useMutation({
    gcTime: 0,
    mutationFn: (body: schemas['WebhookEndpointCreate']) =>
      api.POST('/v1/webhooks/endpoints', {
        body,
      }),
    onSuccess: (result) => {
      if (result.error) {
        return
      }
      getQueryClient().invalidateQueries({
        queryKey: ['webhookEndpoints', 'list'],
      })
    },
  })

export const useEditWebhookEndpoint = () =>
  useMutation({
    mutationFn: (variables: {
      id: string
      body: schemas['WebhookEndpointUpdate']
    }) =>
      api.PATCH('/v1/webhooks/endpoints/{id}', {
        params: {
          path: {
            id: variables.id,
          },
        },
        body: variables.body,
      }),
    onSuccess: (result, variables) => {
      if (result.error) {
        return
      }
      const queryClient = getQueryClient()
      queryClient.invalidateQueries({
        queryKey: ['webhookEndpoints', 'list'],
      })

      queryClient.invalidateQueries({
        queryKey: ['webhookEndpoint', 'id', variables.id],
      })
    },
  })

export const useResetSecretWebhookEndpoint = () =>
  useMutation({
    gcTime: 0,
    mutationFn: (variables: { id: string }) =>
      api.PATCH('/v1/webhooks/endpoints/{id}/secret', {
        params: {
          path: {
            id: variables.id,
          },
        },
      }),
    onSuccess: (_result, _variables) => {
      const queryClient = getQueryClient()
      queryClient.invalidateQueries({
        queryKey: ['webhookEndpoints', 'list'],
      })

      queryClient.invalidateQueries({
        queryKey: ['webhookEndpoint', 'id', _variables.id],
      })

      queryClient.invalidateQueries({
        queryKey: ['webhookDeliveries', 'list'],
      })
    },
  })

export const useDeleteWebhookEndpoint = () =>
  useMutation({
    mutationFn: (variables: { id: string }) =>
      api.DELETE('/v1/webhooks/endpoints/{id}', {
        params: {
          path: {
            id: variables.id,
          },
        },
      }),
    onSuccess: (_result, _variables) => {
      const queryClient = getQueryClient()
      queryClient.invalidateQueries({
        queryKey: ['webhookEndpoints', 'list'],
      })

      queryClient.invalidateQueries({
        queryKey: ['webhookEndpoint', 'id', _variables.id],
      })

      queryClient.invalidateQueries({
        queryKey: ['webhookDeliveries', 'list'],
      })
    },
  })
