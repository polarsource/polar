'use client'

import { BenefitGrants } from '@/components/Benefit/BenefitGrants'
import { BenefitProperties } from '@/components/Benefit/BenefitProperties'
import { BenefitVersionBanner } from '@/components/Benefit/BenefitVersionBanner'
import { BenefitVersionSelect } from '@/components/Benefit/BenefitVersionSelect'
import { DownloadablesSection } from '@/components/Benefit/Downloadables/DownloadablesSection'
import { BenefitLicenseKeys } from '@/components/Benefit/BenefitLicenseKeys'
import UpdateBenefitModalContent from '@/components/Benefit/UpdateBenefitModalContent'
import {
  benefitsDisplayNames,
  resolveBenefitIcon,
} from '@/components/Benefit/utils'
import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { SectionTabs } from '@/components/Shared/SectionTable'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { InlineModal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useModal } from '@/components/Modal/useModal'
import { useToast } from '@/components/Toast/use-toast'
import { useDeleteBenefit } from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { usePushRouteWithoutCache } from '@/utils/router'
import { useSafeCopy } from '@/hooks/clipboard'
import { Copy, Pencil, Trash2 } from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import { parseAsString, useQueryState } from 'nuqs'
import { useCallback, useEffect, useRef, useState } from 'react'

const TABS = ['License keys', 'Grants'] as const

interface ClientPageProps {
  organization: schemas['Organization']
  benefit: schemas['Benefit']
}

const ClientPage: React.FC<ClientPageProps> = ({
  organization,
  benefit,
}: ClientPageProps) => {
  const pushRouteWithoutCache = usePushRouteWithoutCache()
  const { toast } = useToast()
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false

  const safeCopy = useSafeCopy(toast)
  const [tab, setTab] = useState<(typeof TABS)[number]>('License keys')
  const { isShown: isEditShown, show: showEdit, hide: hideEdit } = useModal()
  const [editBenefitId, setEditBenefitId] = useQueryState(
    'edit_benefit',
    parseAsString,
  )

  const {
    isShown: isDeleteShown,
    hide: hideDelete,
    show: showDelete,
  } = useModal()

  const {
    isShown: isDiscardShown,
    hide: hideDiscard,
    show: showDiscard,
  } = useModal()

  const isDirtyRef = useRef(false)

  const requestClose = useCallback(() => {
    if (isDirtyRef.current) {
      showDiscard()
    } else {
      hideEdit()
    }
  }, [showDiscard, hideEdit])

  const handleDiscardConfirm = useCallback(() => {
    hideDiscard()
    hideEdit()
  }, [hideDiscard, hideEdit])

  const handleDirtyChange = useCallback((dirty: boolean) => {
    isDirtyRef.current = dirty
  }, [])

  useEffect(() => {
    if (editBenefitId !== benefit.id) {
      return
    }

    showEdit()
    setEditBenefitId(null)
  }, [benefit.id, editBenefitId, setEditBenefitId, showEdit])

  const deleteBenefit = useDeleteBenefit(organization.id)

  const handleDeleteBenefit = useCallback(() => {
    deleteBenefit.mutateAsync({ id: benefit.id }).then(({ error }) => {
      if (error) {
        toast({
          title: 'Benefit Deletion Failed',
          description: `Error deleting benefit ${benefit.description}: ${extractApiErrorMessage(error)}`,
        })
        return
      }
      toast({
        title: 'Benefit Deleted',
        description: `Benefit ${benefit.description} successfully deleted`,
      })
      pushRouteWithoutCache(`/dashboard/${organization.slug}/products/benefits`)
    })
  }, [deleteBenefit, benefit, toast, organization, pushRouteWithoutCache])

  const actions = [
    managedAsCode
      ? []
      : [
          {
            key: 'edit',
            label: 'Edit benefit',
            icon: <Pencil />,
            onSelect: showEdit,
          },
        ],
    [
      {
        key: 'copy-id',
        label: 'Copy benefit ID',
        icon: <Copy />,
        onSelect: () =>
          void safeCopy(benefit.id).then(() =>
            toast({ title: 'Benefit ID copied' }),
          ),
      },
    ],
    benefit.deletable && !managedAsCode
      ? [
          {
            key: 'delete',
            label: 'Delete benefit',
            icon: <Trash2 />,
            onSelect: showDelete,
          },
        ]
      : [],
  ]
  const properties = (
    <BenefitProperties organization={organization} benefit={benefit} />
  )

  const tabs =
    benefit.type === 'license_keys' ? (
      <SectionTabs
        label="Benefit sections"
        tabs={TABS}
        value={tab}
        onChange={setTab}
      />
    ) : undefined

  return (
    <Box flexDirection="column" width="100%" paddingBottom="3xl">
      <Box
        alignItems="start"
        justifyContent="between"
        gap="l"
        paddingTop="2xl"
        paddingBottom="xl"
      >
        <Box flexDirection="column" rowGap="s" minWidth={0}>
          <Box alignItems="center" gap="m" minWidth={0} flexWrap="wrap">
            <Text variant="heading-xxs" as="h1" truncate>
              {benefit.description || '—'}
            </Text>
            {benefit.visibility === 'private' && (
              <Text variant="caption" color="muted">
                Private
              </Text>
            )}
          </Box>
          <Box alignItems="center" gap="s">
            <Box color="text-tertiary">
              {resolveBenefitIcon(benefit.type, 'size-3.5')}
            </Box>
            <Text color="muted">{benefitsDisplayNames[benefit.type]}</Text>
          </Box>
        </Box>
        <Box alignItems="center" gap="xs" flexShrink={0}>
          <BenefitVersionSelect
            organization={organization}
            benefit={benefit}
            iconOnly
          />
          <ToolbarActionsMenu groups={actions} />
        </Box>
      </Box>
      <Box flexDirection="column" rowGap="xl">
        <BenefitVersionBanner organization={organization} benefit={benefit} />
        <Box flexDirection="column" rowGap="3xl" paddingTop="s">
          {benefit.type === 'downloadables' && (
            <DownloadablesSection benefit={benefit} />
          )}
          {benefit.type === 'license_keys' && tab === 'License keys' ? (
            <BenefitLicenseKeys
              organization={organization}
              benefit={benefit}
              titleSlot={tabs}
            />
          ) : (
            <BenefitGrants
              organization={organization}
              benefit={benefit}
              titleSlot={tabs}
            />
          )}
          <div className="2xl:hidden">
            <Box
              flexDirection="column"
              borderRadius="l"
              borderWidth={1}
              borderStyle="solid"
              borderColor="border-primary"
            >
              {properties}
            </Box>
          </div>
        </Box>
      </Box>

      <InlineModal
        isShown={isEditShown && !managedAsCode}
        hide={requestClose}
        modalContent={
          <UpdateBenefitModalContent
            organization={organization}
            benefit={benefit}
            hideModal={hideEdit}
            requestClose={requestClose}
            onDirtyChange={handleDirtyChange}
          />
        }
      />
      <ConfirmModal
        isShown={isDiscardShown}
        hide={hideDiscard}
        title="Discard changes?"
        description="You have unsaved changes that will be lost."
        onConfirm={handleDiscardConfirm}
        destructiveText="Discard"
        destructive
      />
      <ConfirmModal
        isShown={isDeleteShown}
        hide={hideDelete}
        title={`Delete "${benefit?.description}"`}
        description="Deleting a benefit will remove it from every product & revoke it for existing customers. Are you sure?"
        onConfirm={handleDeleteBenefit}
        destructiveText="Yes, delete"
        destructive
      />
    </Box>
  )
}

export default ClientPage
