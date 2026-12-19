'use client'

import { Field } from '@/components/Events/EventDetailField'
import { EntityLink } from '@/components/Shared/EntityLink'
import { useDiscordGuild, useSlackIntegration } from '@/hooks/queries'
import { useMeter } from '@/hooks/queries/meters'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { type ReactNode } from 'react'
import { githubRepositoryPermissionDisplayNames } from './utils'

const Value = ({
  label,
  children,
  monospace,
  isLoading,
}: {
  label: string
  children?: ReactNode
  monospace?: boolean
  isLoading?: boolean
}) => (
  <Field label={label}>
    {isLoading ? (
      <Text loading placeholderText={label} />
    ) : (
      <Text
        truncate
        monospace={monospace}
        color={children ? undefined : 'muted'}
      >
        {children ?? '—'}
      </Text>
    )}
  </Field>
)

export const DiscordCells = ({
  benefit,
}: {
  benefit: schemas['BenefitDiscord']
}) => {
  const { guild_id, role_id, kick_member } = benefit.properties
  const { data: guild, isLoading } = useDiscordGuild(
    benefit.organization_id,
    guild_id,
  )
  const role = guild?.roles.find((role) => role.id === role_id)

  return (
    <>
      <Value label="Server" isLoading={isLoading}>
        {guild?.name}
      </Value>
      <Value label="Role" isLoading={isLoading}>
        {role?.name ?? role_id}
      </Value>
      <Value label="On revoke">
        {kick_member ? 'Kicks the member' : 'Removes the role'}
      </Value>
    </>
  )
}

export const SlackSharedChannelCells = ({
  benefit,
}: {
  benefit: schemas['BenefitSlackSharedChannel']
}) => {
  const {
    slack_integration_id,
    channel_name_template,
    private: isPrivate,
    archive_on_revoke,
    team_invitees,
  } = benefit.properties
  const { data: integration, isLoading } =
    useSlackIntegration(slack_integration_id)
  const inviteeCount = team_invitees?.length ?? 0

  return (
    <>
      <Value label="Slack app" isLoading={isLoading}>
        {[integration?.display_name, integration?.team_name]
          .filter(Boolean)
          .join(' · ') || undefined}
      </Value>
      <Value label="Channel" monospace>
        {channel_name_template}
      </Value>
      <Value label="Privacy">{isPrivate ? 'Private' : 'Public'}</Value>
      <Value label="Invitees">
        {inviteeCount === 0
          ? 'None'
          : `${inviteeCount} ${inviteeCount === 1 ? 'member' : 'members'}`}
      </Value>
      <Value label="On revoke">
        {archive_on_revoke ? 'Archives the channel' : 'Keeps the channel'}
      </Value>
    </>
  )
}

export const GitHubRepositoryCells = ({
  benefit,
}: {
  benefit: schemas['BenefitGitHubRepository']
}) => {
  const { repository_owner, repository_name, permission } = benefit.properties
  const repository = `${repository_owner}/${repository_name}`

  return (
    <>
      <Field label="Repository" copyValue={repository}>
        <a
          href={`https://github.com/${repository}`}
          target="_blank"
          rel="noopener noreferrer"
          className="min-w-0 hover:underline"
        >
          <Text monospace truncate>
            {repository}
          </Text>
        </a>
      </Field>
      <Value label="Permission">
        {githubRepositoryPermissionDisplayNames[permission]}
      </Value>
    </>
  )
}

export const LicenseKeysCells = ({
  benefit,
}: {
  benefit: schemas['BenefitLicenseKeys']
}) => {
  const { prefix, expires, activations, limit_usage } = benefit.properties

  return (
    <>
      <Value label="Prefix" monospace={!!prefix}>
        {prefix ? `${prefix}-XXXX-XXXX-XXXX` : 'None'}
      </Value>
      <Value label="Expires">
        {expires
          ? `${expires.ttl} ${expires.timeframe}${expires.ttl === 1 ? '' : 's'} after grant`
          : 'Never'}
      </Value>
      <Value label="Activations">
        {activations ? `${activations.limit} per key` : 'Unlimited'}
      </Value>
      {activations && (
        <Value label="Self-serve">
          {activations.enable_customer_admin
            ? 'Customers can deactivate'
            : 'Off'}
        </Value>
      )}
      <Value label="Usage limit">
        {limit_usage ? limit_usage.toLocaleString('en-US') : 'Unlimited'}
      </Value>
    </>
  )
}

export const MeterCreditCells = ({
  benefit,
  organization,
}: {
  benefit: schemas['BenefitMeterCredit']
  organization: schemas['Organization']
}) => {
  const { meter_id, units, rollover, prorate } = benefit.properties
  const { data: meter } = useMeter(meter_id)

  return (
    <>
      <Field label="Meter">
        {meter ? (
          <EntityLink
            kind="meter"
            href={`/dashboard/${organization.slug}/products/meters/${meter.id}`}
          >
            {meter.name}
          </EntityLink>
        ) : (
          <Text color="muted">—</Text>
        )}
      </Field>
      <Value label="Units">{units.toLocaleString('en-US')}</Value>
      <Value label="Rollover">
        {rollover ? 'Unused units roll over' : 'Resets on each grant'}
      </Value>
      <Value label="Proration">
        {prorate ? 'Prorated to the cycle' : 'Granted in full'}
      </Value>
    </>
  )
}
