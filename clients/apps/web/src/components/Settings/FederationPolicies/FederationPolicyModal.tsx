'use client'

import { schemas } from '@polar-sh/client'
import { InlineModalHeader, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { FederationPolicyForm } from './FederationPolicyForm'

export const FederationPolicyModal = ({
  organization,
  policy,
  hide,
}: {
  organization: schemas['Organization']
  policy?: schemas['FederationPolicy']
  hide: () => void
}) => (
  <>
    <InlineModalHeader hide={hide}>
      <Text variant="heading-xxs" as="h2">
        {policy ? 'Edit federation policy' : 'Add federation policy'}
      </Text>
    </InlineModalHeader>
    <Box flexDirection="column" paddingHorizontal="2xl" paddingBottom="2xl">
      <FederationPolicyForm
        organization={organization}
        policy={policy}
        onDone={hide}
      />
    </Box>
  </>
)
