import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { schemas, unwrap } from '@polar-sh/client'
import { useMutation, useQuery } from '@tanstack/react-query'
import { defaultRetry } from './retry'

const invalidateFederationPoliciesQueries = (organizationId: string) =>
  getQueryClient().invalidateQueries({
    queryKey: ['federation_policies', { organizationId }],
  })

export const useFederationPolicies = (organizationId: string) =>
  useQuery({
    queryKey: ['federation_policies', { organizationId }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/organizations/{id}/federation-policies/', {
          params: { path: { id: organizationId }, query: { limit: 100 } },
        }),
      ),
    retry: defaultRetry,
  })

export const useCreateFederationPolicy = (organizationId: string) =>
  useMutation({
    mutationFn: (body: schemas['FederationPolicyCreate']) =>
      api.POST('/v1/organizations/{id}/federation-policies/', {
        params: { path: { id: organizationId } },
        body,
      }),
    onSuccess: ({ error }) => {
      if (error) return
      return invalidateFederationPoliciesQueries(organizationId)
    },
  })

export const useUpdateFederationPolicy = (
  organizationId: string,
  policyId: string,
) =>
  useMutation({
    mutationFn: (body: schemas['FederationPolicyUpdate']) =>
      api.PATCH(
        '/v1/organizations/{id}/federation-policies/{federation_policy_id}',
        {
          params: {
            path: { id: organizationId, federation_policy_id: policyId },
          },
          body,
        },
      ),
    onSuccess: ({ error }) => {
      if (error) return
      invalidateFederationPoliciesQueries(organizationId)
    },
  })

export const useDeleteFederationPolicy = (organizationId: string) =>
  useMutation({
    mutationFn: (policyId: string) =>
      api.DELETE(
        '/v1/organizations/{id}/federation-policies/{federation_policy_id}',
        {
          params: {
            path: { id: organizationId, federation_policy_id: policyId },
          },
        },
      ),
    onSuccess: ({ error }) => {
      if (error) return
      invalidateFederationPoliciesQueries(organizationId)
    },
  })
