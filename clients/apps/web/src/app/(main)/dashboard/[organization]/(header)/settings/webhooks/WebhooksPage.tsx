'use client'

import { DashboardHeaderAction } from '@/components/Layout/DashboardHeader'
import { DashboardBody } from '@/components/Layout/DashboardLayout'
import { useModal } from '@/components/Modal/useModal'
import NewWebhookModal from '@/components/Settings/Webhook/NewWebhookModal'
import WebhookSettings from '@/components/Settings/Webhook/WebhookSettings'
import { schemas } from '@polar-sh/client'
import { InlineModal } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight, Plus } from '@polar-sh/orbit/icons'

export default function ClientPage({
  organization: org,
}: {
  organization: schemas['Organization']
}) {
  const { isShown, show, hide } = useModal()

  return (
    <DashboardBody
      wrapperClassName="max-w-(--breakpoint-md)!"
      title="Webhooks"
      header={
        <Box alignItems="center" columnGap="s">
          <DashboardHeaderAction
            icon={<ArrowUpRight />}
            href="https://polar.sh/docs/integrate/webhooks/endpoints"
            external
          >
            Documentation
          </DashboardHeaderAction>
          <DashboardHeaderAction icon={<Plus />} onClick={show}>
            Add Endpoint
          </DashboardHeaderAction>
        </Box>
      }
    >
      <WebhookSettings org={org} />
      <InlineModal
        isShown={isShown}
        hide={hide}
        modalContent={<NewWebhookModal hide={hide} organization={org} />}
      />
    </DashboardBody>
  )
}
