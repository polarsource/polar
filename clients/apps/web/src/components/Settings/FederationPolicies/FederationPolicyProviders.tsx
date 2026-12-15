'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Cloud, Github, Globe, Server } from '@polar-sh/orbit/icons'
import {
  FEDERATION_POLICY_PRESETS,
  FederationPolicyPreset,
} from './federationPolicyPresets'

const ICONS = {
  aws: Server,
  github: Github,
  google: Cloud,
  custom: Globe,
}

export const FederationPolicyProviderIcon = ({
  preset,
}: {
  preset: FederationPolicyPreset
}) => {
  const Icon = ICONS[preset.value]
  return <Icon size={16} aria-hidden="true" />
}

export const FederationPolicyProviderTiles = ({
  selected,
  onPick,
}: {
  selected?: FederationPolicyPreset['value']
  onPick: (preset: FederationPolicyPreset) => void
}) => (
  <Box display="grid" gridTemplateColumns="repeat(4, 1fr)" gap="s">
    {FEDERATION_POLICY_PRESETS.map((preset) => (
      <button
        key={preset.value}
        type="button"
        title={preset.issuer}
        aria-pressed={selected === preset.value}
        onClick={() => onPick(preset)}
        className="block w-full cursor-pointer rounded-2xl focus-visible:outline-2 focus-visible:outline-offset-2"
      >
        <Box
          flexDirection="column"
          alignItems="center"
          gap="s"
          paddingVertical="l"
          paddingHorizontal="s"
          borderRadius="l"
          borderWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
          backgroundColor={{
            base:
              selected === preset.value
                ? 'background-secondary'
                : 'background-card',
            hover: 'background-secondary',
          }}
          transform={{ active: 'scale(0.98)' }}
          transitionProperty="common"
          transitionDuration="fast"
          ease="decelerate"
        >
          <FederationPolicyProviderIcon preset={preset} />
          <Text variant="caption" align="center">
            {preset.shortLabel}
          </Text>
        </Box>
      </button>
    ))}
  </Box>
)
