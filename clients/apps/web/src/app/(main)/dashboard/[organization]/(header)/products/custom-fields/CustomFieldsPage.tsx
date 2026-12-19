'use client'

import CreateCustomFieldModalContent from '@/components/CustomFields/CreateCustomFieldModalContent'
import { CustomFieldResponses } from '@/components/CustomFields/CustomFieldResponses'
import { CustomFieldsTable } from '@/components/CustomFields/CustomFieldsTable'
import { DashboardBody } from '@/components/Layout/DashboardLayout'
import { useModal } from '@/components/Modal/useModal'
import { SectionTabs } from '@/components/Shared/SectionTable'
import { schemas } from '@polar-sh/client'
import { Button, InlineModal } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { parseAsStringLiteral, useQueryState } from 'nuqs'

const TABS = ['Fields', 'Responses'] as const

const CustomFieldsPage = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const [tab, setTab] = useQueryState(
    'tab',
    parseAsStringLiteral(TABS).withDefault('Fields'),
  )
  const { isShown, show, hide } = useModal()
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  // As tall as the filters beside it on Responses, so the row holds its
  // height from one view to the other.
  const tabs = (
    <Box alignItems="center" minHeight={40}>
      <SectionTabs
        label="Custom field views"
        tabs={TABS}
        value={tab}
        onChange={setTab}
      />
    </Box>
  )

  return (
    <DashboardBody
      title="Custom Fields"
      header={
        managedAsCode ? undefined : (
          <Button type="button" onClick={show}>
            New
          </Button>
        )
      }
    >
      {tab === 'Fields' ? (
        <CustomFieldsTable organization={organization} titleSlot={tabs} />
      ) : (
        <CustomFieldResponses organization={organization} titleSlot={tabs} />
      )}
      <InlineModal
        isShown={isShown && !managedAsCode}
        hide={hide}
        modalContent={
          <CreateCustomFieldModalContent
            organization={organization}
            onCustomFieldCreated={hide}
            hideModal={hide}
          />
        }
      />
    </DashboardBody>
  )
}

export default CustomFieldsPage
