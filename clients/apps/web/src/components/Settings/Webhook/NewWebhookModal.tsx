'use client'

import { toast } from '@/components/Toast/use-toast'
import { useCreateWebhookEndpoint } from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Button, InlineModal, InlineModalHeader, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Form } from '@polar-sh/ui/components/ui/form'
import { useRouter } from 'next/navigation'
import { useForm } from 'react-hook-form'
import {
  FieldApiVersion,
  FieldEvents,
  FieldFormat,
  FieldName,
  FieldUrl,
} from './WebhookForm'
import { WebhookSecret } from './WebhookSecret'

export default function NewWebhookModal({
  organization,
  isShown,
  hide,
  onSuccess,
}: {
  organization: schemas['Organization']
  isShown: boolean
  hide: () => void
  onSuccess?: () => void
}) {
  const router = useRouter()
  const form = useForm<schemas['WebhookEndpointCreate']>({
    defaultValues: { organization_id: organization.id },
  })
  const create = useCreateWebhookEndpoint()
  const endpoint = create.data?.data

  const close = () => {
    if (create.isPending) return
    create.reset()
    form.reset()
    hide()
    if (!endpoint) return
    if (onSuccess) {
      onSuccess()
      return
    }
    router.push(
      `/dashboard/${organization.slug}/settings/webhooks/endpoints/${endpoint.id}`,
    )
  }

  const onSubmit = async (body: schemas['WebhookEndpointCreate']) => {
    const { error } = await create.mutateAsync(body)
    if (error) {
      toast({
        title: 'Webhook Endpoint Creation Failed',
        description: `Error creating Webhook Endpoint: ${extractApiErrorMessage(error)}`,
      })
    }
  }

  return (
    <InlineModal
      isShown={isShown}
      hide={close}
      modalContent={
        endpoint ? (
          <WebhookSecret secret={endpoint.secret} hide={close} />
        ) : (
          <>
            <InlineModalHeader hide={close}>
              <Text as="h2" variant="heading-s">
                Create webhook
              </Text>
            </InlineModalHeader>
            <Form {...form}>
              <form onSubmit={form.handleSubmit(onSubmit)}>
                <Box flexDirection="column" rowGap="xl" padding="xl">
                  <FieldName />
                  <FieldUrl />
                  <FieldFormat />
                  <FieldApiVersion />
                  <FieldEvents />
                  <Button
                    type="submit"
                    loading={create.isPending}
                    disabled={create.isPending}
                  >
                    Create
                  </Button>
                </Box>
              </form>
            </Form>
          </>
        )
      }
    />
  )
}
