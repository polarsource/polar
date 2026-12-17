import { refreshUser } from '@/app/actions'
import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { unwrap } from '@polar-sh/client'
import * as Sentry from '@sentry/nextjs'
import { useMutation, useQuery } from '@tanstack/react-query'
import { defaultRetry } from './retry'

export const useOrganizationInvitation = (token: string) =>
  useQuery({
    queryKey: ['organizationInvitation', token],
    queryFn: () =>
      unwrap(
        api.GET('/v1/organization-invitations/{token}', {
          params: { path: { token } },
        }),
      ),
    retry: false,
  })

export const useAcceptOrganizationInvitation = () =>
  useMutation({
    mutationFn: (token: string) =>
      api.POST('/v1/organization-invitations/accept', { body: { token } }),
    onSuccess: async ({ error }) => {
      if (error) return
      getQueryClient().invalidateQueries({ queryKey: ['organizations'] })
      await refreshUser().catch((e) => Sentry.captureException(e))
    },
  })

export const usePendingOrganizationInvitations = (organizationId: string) =>
  useQuery({
    queryKey: ['organizationInvitations', organizationId],
    queryFn: () =>
      unwrap(
        api.GET('/v1/organizations/{id}/invitations/', {
          params: { path: { id: organizationId } },
        }),
      ),
    retry: defaultRetry,
  })

export const useRevokeOrganizationInvitation = (organizationId: string) =>
  useMutation({
    mutationFn: (invitationId: string) =>
      api.DELETE('/v1/organizations/{id}/invitations/{invitation_id}', {
        params: { path: { id: organizationId, invitation_id: invitationId } },
      }),
    onSuccess: ({ error }) => {
      if (error) return
      return getQueryClient().invalidateQueries({
        queryKey: ['organizationInvitations', organizationId],
      })
    },
  })
