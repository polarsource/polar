'use client'

import AccessTokensSettings from '@/components/Settings/AccessTokenSettings'
import AuthenticationSettings from '@/components/Settings/AuthenticationSettings'
import GeneralSettings from '@/components/Settings/GeneralSettings'
import IdentityVerificationSettings from '@/components/Settings/IdentityVerificationSettings'
import { NotificationDevicesSettings } from '@/components/Settings/NotificationDevicesSettings'
import { NotificationPreferencesSettings } from '@/components/Settings/NotificationPreferencesSettings'
import OAuthSettings from '@/components/Settings/OAuth/OAuthSettings'
import PersonalInformationSettings from '@/components/Settings/PersonalInformationSettings'
import { SettingsSection } from '@/components/Settings/SettingsGroup'
import TwoFactorSettings from '@/components/Settings/TwoFactorSettings'
import UserDeleteSettings from '@/components/Settings/UserDeleteSettings'
import { usePersonalAccessTokens } from '@/hooks/queries'
import { schemas } from '@polar-sh/client'
import { useState } from 'react'

export const NotificationsSettings = ({
  organization,
}: {
  organization: schemas['Organization']
}) => (
  <>
    <SettingsSection
      title={`Notifications for ${organization.name}`}
      description="These settings apply to you only."
    >
      <NotificationPreferencesSettings organization={organization} />
    </SettingsSection>
    <SettingsSection title="Devices">
      <NotificationDevicesSettings />
    </SettingsSection>
  </>
)

export const ProfileSettings = () => (
  <>
    <SettingsSection title="Personal information">
      <PersonalInformationSettings />
    </SettingsSection>
    <SettingsSection title="Identity verification">
      <IdentityVerificationSettings />
    </SettingsSection>
    <SettingsSection title="Appearance">
      <GeneralSettings />
    </SettingsSection>
    <UserDeleteSettings />
  </>
)

export const SecuritySettings = () => (
  <>
    <SettingsSection title="Authentication methods">
      <AuthenticationSettings />
    </SettingsSection>
    <SettingsSection title="Two-factor authentication">
      <TwoFactorSettings />
    </SettingsSection>
  </>
)

export const DeveloperSettings = () => {
  const { data: tokens } = usePersonalAccessTokens()
  const [now] = useState(() => Date.now())
  const hasTokens = !!tokens?.items.some(
    (token) => !token.expires_at || new Date(token.expires_at).getTime() > now,
  )

  return (
    <>
      <SettingsSection title={hasTokens ? 'OAuth apps' : undefined}>
        <OAuthSettings />
      </SettingsSection>
      {hasTokens && (
        <SettingsSection title="Personal access tokens">
          <AccessTokensSettings />
        </SettingsSection>
      )}
    </>
  )
}
