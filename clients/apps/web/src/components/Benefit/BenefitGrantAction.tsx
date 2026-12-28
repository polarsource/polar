import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { toast } from '@/components/Toast/use-toast'
import { useRevokeBenefitGrant } from '@/hooks/queries/benefits'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { CircleX, RotateCcw } from '@polar-sh/orbit/icons'
import {
  UnrevokeBenefitGrantButton,
  useUnrevokeGrant,
} from './UnrevokeBenefitGrantButton'

type Grant = schemas['BenefitGrant']

export const BenefitGrantAction = ({ grant }: { grant: Grant }) =>
  grant.manually_revoked_at ? (
    <UnrevokeBenefitGrantButton grantId={grant.id} />
  ) : grant.is_revoked ? null : (
    <RevokeBenefitGrantButton grant={grant} />
  )

const RevokeBenefitGrantButton = ({ grant }: { grant: Grant }) => {
  const { isShown, show, hide } = useModal()
  const revoke = useRevokeBenefitGrant()

  return (
    <>
      <Button
        variant="ghost"
        size="sm"
        onClick={show}
        loading={revoke.isPending}
      >
        Revoke
      </Button>
      {isShown && (
        <RevokeConfirmModal grant={grant} revoke={revoke} hide={hide} />
      )}
    </>
  )
}

export const BenefitGrantActionMenu = ({ grant }: { grant: Grant }) => {
  const { isShown, show, hide } = useModal()
  const revoke = useRevokeBenefitGrant()
  const unrevoke = useUnrevokeGrant(grant.id)

  if (grant.is_revoked && !grant.manually_revoked_at) return null

  return (
    <>
      <ToolbarActionsMenu
        groups={[
          [
            grant.manually_revoked_at
              ? {
                  key: 'unrevoke',
                  label: 'Unrevoke grant',
                  icon: <RotateCcw />,
                  onSelect: unrevoke.run,
                }
              : {
                  key: 'revoke',
                  label: 'Revoke grant',
                  icon: <CircleX />,
                  onSelect: show,
                },
          ],
        ]}
      />
      {isShown && (
        <RevokeConfirmModal grant={grant} revoke={revoke} hide={hide} />
      )}
    </>
  )
}

const RevokeConfirmModal = ({
  grant,
  revoke,
  hide,
}: {
  grant: Grant
  revoke: ReturnType<typeof useRevokeBenefitGrant>
  hide: () => void
}) => (
  <ConfirmModal
    isShown
    hide={hide}
    title={`Revoke ${grant.benefit.description}?`}
    description={`This revokes this grant${grant.member?.email ? ` for ${grant.member.email}` : ''}. Other grants for the same benefit can still provide access.`}
    destructive
    destructiveText="Revoke benefit"
    onConfirm={async () => {
      const result = await revoke.mutateAsync(grant.id).catch(() => null)
      if (!result) return
      if (result.error) {
        toast({
          title: 'Benefit grant not revoked',
          description: extractApiErrorMessage(result.error),
        })
        return
      }
      toast({ title: 'Benefit grant revoked' })
    }}
  />
)
