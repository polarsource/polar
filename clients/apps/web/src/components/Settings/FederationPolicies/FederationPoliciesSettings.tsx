'use client'

import { useFederationPolicies } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { Button, InlineModal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useModal } from '../../Modal/useModal'
import { SettingsGroup, SettingsGroupRow } from '../SettingsGroup'
import { FederationPolicyModal } from './FederationPolicyModal'
import { FederationPolicyRow } from './FederationPolicyRow'

const TITLE = 'Federation policies'

const FederationPoliciesSettings = ({
  organization,
}: {
  organization: schemas['Organization']
}) => {
  const policies = useFederationPolicies(organization.id)
  const { isShown, show, hide } = useModal()
  const items = policies.data?.items ?? []

  return (
    <>
      <SettingsGroup title={TITLE}>
        {items.length > 0
          ? items.map((policy) => (
              <SettingsGroupRow key={policy.id}>
                <FederationPolicyRow
                  organization={organization}
                  policy={policy}
                />
              </SettingsGroupRow>
            ))
          : policies.data && (
              <Box paddingHorizontal="xl" paddingVertical="l">
                <Text color="muted">
                  No policies yet. Add one to let a CI job or cloud workload use
                  the API without a stored token.
                </Text>
              </Box>
            )}
        <Box paddingHorizontal="xl" paddingVertical="l">
          <Button onClick={show} size="sm">
            Add policy
          </Button>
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
