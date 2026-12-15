'use client'

import GitHubIcon from '@/components/Icons/GitHubIcon'
import { Text } from '@polar-sh/orbit'
import type { SVGProps } from 'react'
import { Box } from '@polar-sh/orbit/Box'
import { CircleCheck, Cloud, Globe, Server } from '@polar-sh/orbit/icons'
import {
  FEDERATION_POLICY_PRESETS,
  FederationPolicyPreset,
} from './federationPolicyPresets'

const VercelIcon = (props: SVGProps<SVGSVGElement>) => (
  <svg {...props} viewBox="0 0 24 24" fill="currentColor">
    <path d="M12 2 23 21H1z" />
  </svg>
)

const MicrosoftIcon = (props: SVGProps<SVGSVGElement>) => (
  <svg {...props} viewBox="0 0 24 24" fill="currentColor">
    <path d="M2 2h9.5v9.5H2zM12.5 2H22v9.5h-9.5zM2 12.5h9.5V22H2zM12.5 12.5H22V22h-9.5z" />
  </svg>
)

const BRAND_ICONS = {
  github: GitHubIcon,
  vercel: VercelIcon,
  azure: MicrosoftIcon,
}
const ICONS = { aws: Server, google: Cloud, custom: Globe }

export const FederationPolicyProviderIcon = ({
  preset,
}: {
  preset: FederationPolicyPreset
}) => {
  if (
    preset.value === 'github' ||
    preset.value === 'vercel' ||
    preset.value === 'azure'
  ) {
    const BrandIcon = BRAND_ICONS[preset.value]
    return <BrandIcon width={16} height={16} aria-hidden="true" />
  }
  const Icon = ICONS[preset.value]
  return <Icon size={16} aria-hidden="true" />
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
