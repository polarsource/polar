'use client'

import { toast } from '@/components/Toast/use-toast'
import {
  useDeleteFederationPolicy,
  useListOrganizationMembers,
} from '@/hooks/queries'
import {
  extractApiErrorMessage,
  isSessionNotFreshError,
} from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Button, InlineModal, InlineModalHeader, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { EllipsisVertical } from '@polar-sh/orbit/icons'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@polar-sh/ui/components/ui/dropdown-menu'
import { ConfirmModal } from '../../Modal/ConfirmModal'
import { useModal } from '../../Modal/useModal'
import { getFederationPolicyPreset } from './federationPolicyPresets'
import { FederationPolicyModal } from './FederationPolicyModal'
import { FederationPolicyProviderIcon } from './FederationPolicyProviders'
import { formatScopes } from './federationPolicyScopes'
import { FederationPolicySnippet } from './FederationPolicySnippet'
import { describePolicy } from './federationPolicySubjects'

export const FederationPolicyRow = ({
  organization,
  policy,
}: {
  organization: schemas['Organization']
  policy: schemas['FederationPolicy']
}) => {
  const {
    isShown: editModalShown,
    show: showEditModal,
    hide: hideEditModal,
  } = useModal()
  const {
    isShown: snippetModalShown,
    show: showSnippetModal,
    hide: hideSnippetModal,
  } = useModal()
  const {
    isShown: deleteModalShown,
    show: showDeleteModal,
    hide: hideDeleteModal,
  } = useModal()
  const deletePolicy = useDeleteFederationPolicy(organization.id)

  const onDelete = async () => {
    const { error } = await deletePolicy.mutateAsync(policy.id)
    if (error && !isSessionNotFreshError(error)) {
      toast({
        title: 'Could not delete federation policy',
        description: extractApiErrorMessage(error),
      })
    }
  }

  const preset = getFederationPolicyPreset(policy.issuer)
  const { data: members } = useListOrganizationMembers(organization.id)
  const { title, details } = describePolicy(preset, policy, members?.items)

  return (
    <>
      <Box alignItems="center" justifyContent="between" gap="m" width="100%">
        <Box alignItems="center" gap="m" minWidth={0}>
          <Box
            width={32}
            height={32}
            flexShrink={0}
            alignItems="center"
            justifyContent="center"
            borderRadius="m"
            backgroundColor="background-secondary"
            color="text-secondary"
          >
            <FederationPolicyProviderIcon preset={preset} />
          </Box>
          <Box flexDirection="column" gap="xs" minWidth={0}>
            <Text variant="title" truncate title={policy.subject}>
              {title}
            </Text>
            <Text variant="caption" color="muted" truncate>
              {details.join(' · ')}
            </Text>
          </Box>
        </Box>
        <Box alignItems="center" gap="m" flexShrink={0}>
          <Text
            variant="caption"
            color="muted"
            title={policy.scopes.join(', ')}
          >
            {formatScopes(policy.scopes)}
          </Text>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                size="icon"
                variant="ghost"
                aria-label="Federation policy actions"
                loading={deletePolicy.isPending}
              >
                <EllipsisVertical size={16} aria-hidden="true" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onClick={showSnippetModal}>
                Connect workload
              </DropdownMenuItem>
              <DropdownMenuItem onClick={showEditModal}>Edit</DropdownMenuItem>
              <DropdownMenuItem onClick={showDeleteModal}>
                Delete
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </Box>
      </Box>
      <ConfirmModal
        isShown={deleteModalShown}
        hide={hideDeleteModal}
        onConfirm={onDelete}
        title="Delete federation policy"
        description="This workload stops getting new access tokens. Any it already has keep working until they expire, within the hour."
        destructive
      />
      <InlineModal
        isShown={snippetModalShown}
        hide={hideSnippetModal}
        modalContent={
          <>
            <InlineModalHeader hide={hideSnippetModal}>
              <Text variant="heading-xxs" as="h2">
                Connect workload
              </Text>
            </InlineModalHeader>
            <Box
              flexDirection="column"
              gap="l"
              paddingHorizontal="2xl"
              paddingBottom="2xl"
            >
              <FederationPolicySnippet preset={preset} policy={policy} />
            </Box>
          </>
        }
      />
      <InlineModal
        isShown={editModalShown}
        hide={hideEditModal}
        modalContent={
          <FederationPolicyModal
            organization={organization}
            policy={policy}
            hide={hideEditModal}
          />
        }
      />
    </>
  )
}
