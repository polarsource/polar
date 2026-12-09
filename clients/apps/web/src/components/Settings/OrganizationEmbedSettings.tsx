import {
  useAddOrganizationEmbedHosts,
  useOrganizationEmbedStatus,
  useRemoveOrganizationEmbedHost,
} from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Box } from '@polar-sh/orbit/Box'
import { Button } from '@polar-sh/orbit/Button'
import { Input } from '@polar-sh/orbit/Input'
import { Text } from '@polar-sh/orbit/Text'
import { X } from '@polar-sh/orbit/icons'
import React, { useState } from 'react'
import { toast } from '../Toast/use-toast'
import { EmbedHostWalletStatus } from './EmbedHostWalletStatus'
import { SettingsGroup, SettingsGroupItem } from './SettingsGroup'

const NO_HOSTS: string[] = []

interface OrganizationEmbedSettingsProps {
  organization: schemas['Organization']
  readOnly: boolean
}

const OrganizationEmbedSettings: React.FC<OrganizationEmbedSettingsProps> = ({
  organization,
  readOnly,
}) => {
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)

  const addHosts = useAddOrganizationEmbedHosts(organization.id)
  const removeHost = useRemoveOrganizationEmbedHost(organization.id)
  const isPending = addHosts.isPending || removeHost.isPending
  const { data: embedStatus } = useOrganizationEmbedStatus(organization.id)
  const hosts = embedStatus?.embed_hosts ?? NO_HOSTS
  const shared = embedStatus?.shared_hosts ?? NO_HOSTS
  const sharedHosts = new Set(shared)
  const walletHosts = new Set(embedStatus?.wallet_hosts ?? NO_HOSTS)
  const pendingWalletHosts = new Set(
    embedStatus?.pending_wallet_hosts ?? NO_HOSTS,
  )

  const saved = (
    error: Parameters<typeof extractApiErrorMessage>[0] | undefined,
  ) => {
    if (!error) {
      setError(null)
      return true
    }
    const message = extractApiErrorMessage(error)
    setError(message)
    toast({
      title: 'Embedding settings update failed',
      description: message,
    })
    return false
  }

  const add = async () => {
    const entries = draft.split(/[\s,]+/).filter(Boolean)
    if (entries.length === 0) {
      return
    }
    const { error } = await addHosts.mutateAsync(entries)
    if (saved(error)) {
      setDraft('')
    }
  }

  const remove = async (host: string) => {
    const { error } = await removeHost.mutateAsync(host)
    saved(error)
  }

  return (
    <SettingsGroup>
      <SettingsGroupItem
        title={
          shared.length === 0 ? (
            'Embed hosts'
          ) : (
            <Box as="span" display="inline-flex" alignItems="center" gap="s">
              Embed hosts
              <Text fontSize={1} lineHeight="snug" color="text-warning">
                {shared.length === 1
                  ? '1 host is too broad'
                  : `${shared.length} hosts are too broad`}
              </Text>
            </Box>
          )
        }
        description="Only these hosts can embed your checkout."
        layout="stacked"
      >
        <Box flexDirection="column" gap="m" width="100%">
          {hosts.length > 0 ? (
            <Box
              as="ul"
              flexDirection="column"
              gap="xs"
              maxHeight={320}
              overflowY="auto"
            >
              {hosts.map((host) => (
                <Box
                  as="li"
                  key={host}
                  display="flex"
                  alignItems="center"
                  justifyContent="between"
                  gap="m"
                  paddingVertical="s"
                  paddingHorizontal="m"
                  backgroundColor="background-card"
                  borderRadius="s"
                >
                  <Box flexDirection="column">
                    <Box alignItems="center" gap="s">
                      <Text fontSize={3} textWrap="pretty">
                        {host}
                      </Text>
                      {embedStatus ? (
                        <EmbedHostWalletStatus
                          host={host}
                          hasWalletPayments={walletHosts.has(host)}
                          hasPendingWalletPayments={pendingWalletHosts.has(
                            host,
                          )}
                        />
                      ) : null}
                    </Box>
                    {sharedHosts.has(host) ? (
                      <Text fontSize={1} lineHeight="snug" color="text-warning">
                        {`${host.replace('*.', '')} hosts other people's sites. Any of them can embed your checkout.`}
                      </Text>
                    ) : null}
                  </Box>
                  {readOnly ? null : (
                    <Button
                      variant="ghost"
                      size="icon"
                      type="button"
                      aria-label={`Remove ${host}`}
                      onClick={() => remove(host)}
                      loading={isPending}
                    >
                      <X className="h-4 w-4" />
                    </Button>
                  )}
                </Box>
              ))}
            </Box>
          ) : null}

          {readOnly ? null : (
            <Box gap="s" alignItems="start">
              <Input
                value={draft}
                aria-label="Embed hosts"
                placeholder="example.com, *.example.com"
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !isPending) {
                    e.preventDefault()
                    add()
                  }
                }}
              />
              <Button
                type="button"
                onClick={add}
                disabled={draft.trim().length === 0}
                loading={isPending}
              >
                Add
              </Button>
            </Box>
          )}

          {error === null ? null : (
            <Text fontSize={1} lineHeight="snug" color="text-danger">
              {error}
            </Text>
          )}

          <Text fontSize={1} lineHeight="snug" color="text-secondary">
            Add every host at once, separated by commas or spaces. Write each
            host on its own, without a scheme: example.com, *.example.com for
            any subdomain, or localhost:3000 with a port. HTTPS is always
            allowed, and HTTP too on localhost and private addresses.
          </Text>
        </Box>
      </SettingsGroupItem>
    </SettingsGroup>
  )
}

export default OrganizationEmbedSettings
