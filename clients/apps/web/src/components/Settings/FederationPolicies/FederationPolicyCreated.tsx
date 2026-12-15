'use client'

import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check } from '@polar-sh/orbit/icons'
import { FederationPolicyPreset } from './federationPolicyPresets'
import { FederationPolicyProviderIcon } from './FederationPolicyProviders'
import { formatScopeCount } from './federationPolicyScopes'
import { FederationPolicySnippet } from './FederationPolicySnippet'
import {
  FederationPolicyStepAction,
  STEP_REVEAL_CLASS_NAME,
} from './FederationPolicyStep'

const Fact = ({ label, value }: { label: string; value: string }) => (
  <Box flexDirection="column" gap="xs" minWidth={0}>
    <Text variant="caption" color="muted">
      {label}
    </Text>
    <Text truncate>{value}</Text>
  </Box>
)

export const FederationPolicyCreated = ({
  preset,
  policy,
  organizationId,
  onDone,
}: {
  preset: FederationPolicyPreset
  policy: schemas['FederationPolicy']
  organizationId: string
  onDone: () => void
}) => (
  <div className={STEP_REVEAL_CLASS_NAME}>
    <Box
      as="form"
      flexDirection="column"
      gap="xl"
      onSubmit={(event) => {
        event.preventDefault()
        onDone()
      }}
    >
      <Box alignItems="center" gap="m">
        <Box
          width={32}
          height={32}
          flexShrink={0}
          alignItems="center"
          justifyContent="center"
          borderRadius="full"
          backgroundColor="background-inverse"
        >
          <Text as="span" color="inverse">
            <Check size={16} strokeWidth={2.5} aria-hidden="true" />
          </Text>
        </Box>
        <Box flexDirection="column" gap="xs">
          <Text variant="heading-xxs">Policy added</Text>
          <Text variant="caption" color="muted">
            Your workload can now trade its ID token for a Polar access token.
          </Text>
        </Box>
      </Box>
      <Box
        display="grid"
        gridTemplateColumns={{ base: '1fr', sm: '1fr 2fr 1fr' }}
        gap="l"
        padding="l"
        borderRadius="l"
        backgroundColor="background-secondary"
      >
        <Box alignItems="center" gap="s" minWidth={0}>
          <FederationPolicyProviderIcon preset={preset} />
          <Fact
            label="Provider"
            value={preset.value === 'custom' ? policy.issuer : preset.label}
          />
        </Box>
        <Fact label="Workload" value={policy.subject} />
        <Fact label="Scopes" value={formatScopeCount(policy.scopes.length)} />
      </Box>
      <Box flexDirection="column" gap="s">
        <Text variant="title">Get an access token</Text>
        <Text variant="caption" color="muted">
          Run this in your workload. The access token lasts an hour, and each ID
          token works once, so fetch a fresh one every time.
        </Text>
      </Box>
      <FederationPolicySnippet
        preset={preset}
        policy={policy}
        organizationId={organizationId}
      />
      <FederationPolicyStepAction>Done</FederationPolicyStepAction>
    </Box>
  </div>
)
