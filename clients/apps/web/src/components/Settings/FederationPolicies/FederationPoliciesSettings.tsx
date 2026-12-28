'use client'

import { useFederationPolicies } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Button, InlineModal } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { useModal } from '../../Modal/useModal'
import { SettingsGroup, SettingsGroupRow } from '../SettingsGroup'
import { FederationPolicyForm } from './FederationPolicyForm'
import { FederationPolicyModal } from './FederationPolicyModal'
import { FederationPolicyRow } from './FederationPolicyRow'

const FederationPoliciesSettings = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const policies = useFederationPolicies(organization.id)
  const { isShown, show, hide } = useModal()
  const items = policies.data?.items ?? []
  const [setupInline, setSetupInline] = useState(false)
  // Stays open after the first policy is created, so its snippet is still shown
  if (policies.data && items.length === 0 && !setupInline) setSetupInline(true)

  if (setupInline) {
    return (
      <FederationPolicyForm
        organization={organization}
        onDone={() => setSetupInline(false)}
      />
    )
  }

  return (
    <>
      <SettingsGroup title="Federation policies">
        {items.map((policy) => (
          <SettingsGroupRow key={policy.id}>
            <FederationPolicyRow organization={organization} policy={policy} />
          </SettingsGroupRow>
        ))}
        <Box justifyContent="end" paddingHorizontal="xl" paddingVertical="l">
          <Button onClick={show}>Add policy</Button>
        </Box>
      </SettingsGroup>
      <InlineModal
        isShown={isShown}
        hide={hide}
        modalContent={
          <FederationPolicyModal organization={organization} hide={hide} />
        }
      />
    </>
  )
}

export default FederationPoliciesSettings
