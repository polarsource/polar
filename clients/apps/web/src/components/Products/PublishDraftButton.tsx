import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { toast } from '@/components/Toast/use-toast'
import { useHasPermission } from '@/hooks/permissions'
import { usePublishCatalog } from '@/hooks/queries/catalogs'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { Button, Input } from '@polar-sh/orbit'
import { useState } from 'react'

export const PublishDraftButton = ({
  organizationId,
  catalogId,
  draftName,
}: {
  organizationId: string
  catalogId: string
  draftName: string | null
}) => {
  const { isShown, show, hide } = useModal()
  const [name, setName] = useState('')
  const publish = usePublishCatalog()
  const canPublish = useHasPermission(organizationId, 'catalog:publish')

  const onConfirm = async () => {
    const { data, error } = await publish.mutateAsync({
      id: catalogId,
      name: name.trim() || undefined,
    })
    if (error) {
      toast({
        title: 'Could not publish version',
        description: extractApiErrorMessage(error),
      })
      return
    }
    toast({
      title: `${data.name ?? 'Version'} published`,
      description: 'New checkouts now use this version.',
    })
  }

  if (!canPublish) return null

  return (
    <>
      <Button
        onClick={() => {
          setName(draftName ?? '')
          show()
        }}
      >
        Publish
      </Button>
      <ConfirmModal
        isShown={isShown}
        hide={hide}
        onConfirm={onConfirm}
        title="Publish this version?"
        description="New checkouts will use its products and benefits. Existing customers stay on their current versions until moved."
        body={
          <Input
            value={name}
            placeholder="Name (optional)"
            aria-label="Version name"
            onChange={(e) => setName(e.target.value)}
          />
        }
      />
    </>
  )
}
