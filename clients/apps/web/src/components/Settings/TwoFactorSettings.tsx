'use client'

import {
  useBackupCodesEnroll,
  useBackupCodesStatus,
  useTOTPStatus,
  useTOTPDelete,
} from '@/hooks'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { Button, Text } from '@polar-sh/orbit'
import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { useState } from 'react'
import TOTPSetupModal from './TOTPSetupModal'
import BackupCodesModal from './BackupCodesModal'
import BackupCodesRegenerateModal from './BackupCodesRegenerateModal'
import { toast } from '../Toast/use-toast'
import {
  KeyRound as KeyRoundIcon,
  ShieldCheck as ShieldCheckIcon,
} from '@polar-sh/orbit/icons'
import { SettingsGroup, SettingsGroupRow } from './SettingsGroup'
const AuthenticationMethod = ({
  icon,
  title,
  subtitle,
  action,
}: {
  icon: React.ReactNode
  title: React.ReactNode
  subtitle: React.ReactNode
  action: React.ReactNode
}) => {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-center">
        <div className="flex self-start md:self-center">{icon}</div>
        <div className="grow">
          <Text fontWeight="medium">{title}</Text>
          <Text color="text-secondary">{subtitle}</Text>
        </div>
        <div className="flex-0">{action}</div>
      </div>
    </div>
  )
}

const TwoFactorSettings = () => {
  const totpStatus = useTOTPStatus()
  const totpDelete = useTOTPDelete()
  const backupCodesStatus = useBackupCodesStatus()
  const backupCodesEnroll = useBackupCodesEnroll()

  const {
    isShown: isTOTPModalShown,
    show: showTOTPModal,
    hide: hideTOTPModal,
  } = useModal()

  const {
    isShown: isDeleteConfirmShown,
    show: showDeleteConfirmModal,
    hide: hideDeleteConfirmModal,
  } = useModal()

  const {
    isShown: isBackupCodesModalShown,
    show: showBackupCodesModal,
    hide: hideBackupCodesModal,
  } = useModal()

  const {
    isShown: isBackupCodesRegenerateModalShown,
    show: showBackupCodesRegenerateModal,
    hide: hideBackupCodesRegenerateModal,
  } = useModal()

  const [newBackupCodes, setNewBackupCodes] = useState<string[] | null>(null)

  const handleDeleteTOTP = async () => {
    const { error } = await totpDelete.mutateAsync()
    if (error) {
      toast({
        title: 'Error',
        description: extractApiErrorMessage(error),
        variant: 'error',
      })
      return
    }
    hideDeleteConfirmModal()
    toast({ title: 'Two-factor authentication disabled' })
  }

  return (
    <div>
      <SettingsGroup>
        <SettingsGroupRow>
          <AuthenticationMethod
            icon={<ShieldCheckIcon />}
            title="Authenticator App"
            subtitle={
              totpStatus.data?.enabled
                ? "You're using an authenticator app to sign in securely."
                : 'Add an extra layer of security when you sign in.'
            }
            action={
              totpStatus.data?.enabled ? (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={showDeleteConfirmModal}
                  loading={totpDelete.isPending}
                >
                  Disable
                </Button>
              ) : (
                <Button size="sm" onClick={showTOTPModal}>
                  Set Up
                </Button>
              )
            }
          />
        </SettingsGroupRow>

        {totpStatus.data?.enabled && (
          <SettingsGroupRow>
            <AuthenticationMethod
              icon={<KeyRoundIcon />}
              title="Backup Codes"
              subtitle={
                backupCodesStatus.data
                  ? `${backupCodesStatus.data.codes - backupCodesStatus.data.used_codes} remaining`
                  : 'Generate backup codes for emergency access.'
              }
              action={
                backupCodesStatus.data?.codes &&
                backupCodesStatus.data.codes > 0 ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={showBackupCodesRegenerateModal}
                    loading={backupCodesEnroll.isPending}
                  >
                    Regenerate
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    onClick={async () => {
                      const { data, error } =
                        await backupCodesEnroll.mutateAsync()
                      if (error) {
                        toast({
                          title: 'Error',
                          description: extractApiErrorMessage(error),
                          variant: 'error',
                        })
                        return
                      }
                      if (data?.codes) {
                        setNewBackupCodes(data.codes)
                        showBackupCodesModal()
                      }
                    }}
                    loading={backupCodesEnroll.isPending}
                  >
                    Generate
                  </Button>
                )
              }
            />
          </SettingsGroupRow>
        )}
      </SettingsGroup>

      <TOTPSetupModal
        isShown={isTOTPModalShown}
        hide={hideTOTPModal}
        onEnabled={async () => {
          hideTOTPModal()
          const { data, error } = await backupCodesEnroll.mutateAsync()
          if (error) {
            toast({
              title: 'Error',
              description: extractApiErrorMessage(error),
              variant: 'error',
            })
            return
          }
          if (data?.codes) {
            setNewBackupCodes(data.codes)
            showBackupCodesModal()
          }
        }}
      />

      <ConfirmModal
        isShown={isDeleteConfirmShown}
        hide={hideDeleteConfirmModal}
        title="Disable Authenticator App?"
        description="You'll no longer be asked for a code when you sign in, and your backup codes will stop working. You can turn it back on anytime."
        destructive
        destructiveText="Disable"
        onConfirm={handleDeleteTOTP}
      />

      <BackupCodesRegenerateModal
        isShown={isBackupCodesRegenerateModalShown}
        hide={hideBackupCodesRegenerateModal}
        onRegenerate={async () => {
          const { data, error } = await backupCodesEnroll.mutateAsync()
          if (error) {
            toast({
              title: 'Error',
              description: extractApiErrorMessage(error),
              variant: 'error',
            })
            return null
          }
          if (data?.codes) {
            setNewBackupCodes(data.codes)
            showBackupCodesModal()
            return data
          }
          return null
        }}
      />

      <BackupCodesModal
        isShown={isBackupCodesModalShown}
        hide={hideBackupCodesModal}
        codes={newBackupCodes || []}
      />
    </div>
  )
}

export default TwoFactorSettings
