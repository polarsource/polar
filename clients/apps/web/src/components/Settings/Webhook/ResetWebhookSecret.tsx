import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { toast } from '@/components/Toast/use-toast'
import { useResetSecretWebhookEndpoint } from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { Button, InlineModal } from '@polar-sh/orbit'
import { WebhookSecret } from './WebhookSecret'

export function ResetWebhookSecret({ endpointId }: { endpointId: string }) {
  const confirm = useModal()
  const resetSecret = useResetSecretWebhookEndpoint()
  const secret = resetSecret.data?.data?.secret

  const handleReset = async () => {
    const { error } = await resetSecret.mutateAsync({ id: endpointId })
    if (error) {
      toast({
        title: 'Webhook Secret Reset Failed',
        description: `Error resetting Webhook Secret: ${extractApiErrorMessage(error)}`,
      })
    }
  }

  return (
    <>
      <Button variant="secondary" onClick={confirm.show}>
        Reset Secret
      </Button>
      <ConfirmModal
        title="Reset Webhook Secret"
        description="The current secret will stop working immediately. Copy the new secret when it appears and update your server to keep verifying deliveries."
        destructive
        destructiveText="Reset Secret"
        onConfirm={handleReset}
        isShown={confirm.isShown}
        hide={confirm.hide}
      />
      {secret && (
        <InlineModal
          isShown
          hide={resetSecret.reset}
          modalContent={
            <WebhookSecret secret={secret} hide={resetSecret.reset} />
          }
        />
      )}
    </>
  )
}
