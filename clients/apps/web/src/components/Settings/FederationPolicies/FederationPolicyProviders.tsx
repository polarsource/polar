'use client'

import AWSIcon from '@/components/Icons/AWSIcon'
import GitHubIcon from '@/components/Icons/GitHubIcon'
import GoogleIcon from '@/components/Icons/GoogleIcon'
import VercelIcon from '@/components/Icons/VercelIcon'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CircleCheck, Globe } from '@polar-sh/orbit/icons'
import {
  FEDERATION_POLICY_PRESETS,
  FederationPolicyPreset,
} from './federationPolicyPresets'

const BRAND_ICONS = {
  github: GitHubIcon,
  vercel: VercelIcon,
  aws: AWSIcon,
  google: GoogleIcon,
}

export const FederationPolicyProviderIcon = ({
  preset,
}: {
  preset: FederationPolicyPreset
}) => {
  if (preset.value === 'custom') return <Globe size={16} aria-hidden="true" />
  const Icon = BRAND_ICONS[preset.value]
  return <Icon width={16} height={16} aria-hidden="true" />
}

export const FederationPolicyProviderCards = ({
  selected,
  onPick,
}: {
  selected: FederationPolicyPreset['value']
  onPick: (preset: FederationPolicyPreset) => void
}) => (
  <Box
    display="grid"
    gridTemplateColumns={{ base: '1fr', sm: 'repeat(2, minmax(0, 1fr))' }}
    gap="s"
    role="radiogroup"
    aria-label="Identity provider"
  >
    {FEDERATION_POLICY_PRESETS.map((preset) => {
      const active = preset.value === selected
      return (
        <label
          key={preset.value}
          className="block w-full cursor-pointer rounded-2xl text-left has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2"
        >
          <input
            type="radio"
            name="federation-policy-provider"
            value={preset.value}
            checked={active}
            onChange={() => onPick(preset)}
            className="sr-only"
          />
          <Box
            position="relative"
            alignItems="center"
            gap="m"
            height="100%"
            padding="m"
            borderRadius="l"
            borderWidth={1}
            borderStyle="solid"
            borderColor={active ? 'border-primary' : 'border-secondary'}
            backgroundColor={{
              base: active ? 'background-secondary' : 'background-primary',
              hover: 'background-secondary',
            }}
            transform={{ active: 'scale(0.98)' }}
            transitionProperty="common"
            transitionDuration="fast"
            ease="decelerate"
          >
            {active && (
              <Box position="absolute" top={10} right={10}>
                <CircleCheck size={14} aria-hidden="true" />
              </Box>
            )}
            <Box
              width={32}
              height={32}
              flexShrink={0}
              alignItems="center"
              justifyContent="center"
              borderRadius="m"
              borderWidth={1}
              borderStyle="solid"
              borderColor="border-primary"
              backgroundColor="background-primary"
            >
              <FederationPolicyProviderIcon preset={preset} />
            </Box>
            <Box flexDirection="column" gap="xs" minWidth={0}>
              <Text variant="title">{preset.label}</Text>
              <Text variant="caption" color="muted">
                {preset.runs}
              </Text>
            </Box>
          </Box>
        </label>
      )
    })}
  </Box>
)
