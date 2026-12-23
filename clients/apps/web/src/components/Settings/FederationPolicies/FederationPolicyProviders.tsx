'use client'

import LogoIcon from '@/components/Brand/logos/LogoIcon'
import AWSIcon from '@/components/Icons/AWSIcon'
import GitHubIcon from '@/components/Icons/GitHubIcon'
import GoogleIcon from '@/components/Icons/GoogleIcon'
import VercelIcon from '@/components/Icons/VercelIcon'
import { useAuth } from '@/hooks'
import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { Input, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CircleCheck, Globe } from '@polar-sh/orbit/icons'
import {
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useFormContext } from 'react-hook-form'
import {
  FEDERATION_POLICY_PRESETS,
  FederationPolicyPreset,
} from './federationPolicyPresets'
import {
  buildVercelSubject,
  getVercelTeam,
  parseVercelSubject,
} from './federationPolicySubjects'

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
  if (preset.value === 'cli') return <LogoIcon size={16} />
  const Icon = BRAND_ICONS[preset.value]
  return <Icon width={16} height={16} aria-hidden="true" />
}

const FederationPolicyProviderCards = ({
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

// Pasting a full issuer URL after the prefilled prefix would repeat it
const dropRepeatedPrefix = (value: string, prefix?: string) =>
  prefix ? value.slice(Math.max(value.lastIndexOf(prefix), 0)) : value

export const FederationPolicyProviderFields = ({
  preset,
  onChange,
}: {
  preset: FederationPolicyPreset
  onChange: (preset: FederationPolicyPreset) => void
}) => {
  const { currentUser } = useAuth()
  const { control, setValue, getValues, clearErrors } =
    useFormContext<schemas['FederationPolicyCreate']>()

  const onPickProvider = (next: FederationPolicyPreset) => {
    if (next.value === preset.value) return
    onChange(next)
    clearErrors()
    setValue('issuer', next.issuer ?? next.issuerPrefix ?? '')
    setValue('subject', next.value === 'cli' ? (currentUser?.id ?? '') : '')
    if (next.value === 'cli' || preset.value === 'cli') {
      setValue('audience', next.value === 'cli' ? CONFIG.BASE_URL : '')
    }
  }

  return (
    <>
      <FederationPolicyProviderCards
        selected={preset.value}
        onPick={onPickProvider}
      />
      <Text color="muted">{preset.explainer}</Text>
      {preset.issuer ? (
        <Box flexDirection="column" gap="xs">
          <Text as="label" variant="title" htmlFor="federation-policy-issuer">
            Issuer URL
          </Text>
          <Input
            id="federation-policy-issuer"
            value={preset.issuer}
            readOnly
            className="font-mono"
          />
        </Box>
      ) : (
        <FormField
          control={control}
          name="issuer"
          rules={{
            required: 'Enter the issuer URL',
            pattern: preset.issuerPattern
              ? {
                  value: preset.issuerPattern,
                  message:
                    preset.issuerPatternMessage ?? 'Enter the issuer URL',
                }
              : {
                  value: /^https:\/\/\S+$/,
                  message: 'Enter a URL that starts with https://',
                },
          }}
          render={({ field }) => (
            <FormItem>
              <FormLabel>Issuer URL</FormLabel>
              <FormControl>
                <Input
                  {...field}
                  onChange={(event) => {
                    const issuer = dropRepeatedPrefix(
                      event.target.value,
                      preset.issuerPrefix,
                    )
                    field.onChange(issuer)
                    clearErrors('issuer')
                    const subject = parseVercelSubject(getValues('subject'))
                    if (preset.value === 'vercel' && subject) {
                      setValue(
                        'subject',
                        buildVercelSubject({
                          ...subject,
                          team: getVercelTeam(issuer),
                        }),
                      )
                    }
                  }}
                  placeholder={preset.issuerPlaceholder}
                  autoComplete="off"
                  spellCheck={false}
                />
              </FormControl>
              <FormDescription>{preset.issuerDescription}</FormDescription>
              <FormMessage />
            </FormItem>
          )}
        />
      )}
    </>
  )
}
