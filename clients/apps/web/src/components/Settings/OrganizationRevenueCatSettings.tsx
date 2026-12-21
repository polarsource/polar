import {
  useConnectRevenueCat,
  useDisconnectRevenueCat,
  useRevenueCatIntegration,
} from '@/hooks/queries/revenuecat'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Alert } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Button } from '@polar-sh/orbit/Button'
import { Input } from '@polar-sh/orbit/Input'
import { Text } from '@polar-sh/orbit/Text'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { useState } from 'react'
import { ConfirmModal } from '../Modal/ConfirmModal'
import { toast } from '../Toast/use-toast'
import { SettingsGroup, SettingsGroupItem } from './SettingsGroup'

interface Props {
  organization: schemas['Organization']
}

const IntegrationAlert = ({
  integration,
}: {
  integration: schemas['RevenueCatIntegration']
}) => {
  if (integration.status === 'invalid_credentials') {
    return (
      <Alert
        variant="warning"
        title="RevenueCat rejected the API key"
        description="Nothing is sent to RevenueCat until you save a new key. Payments made in the meantime won't be reported."
      />
    )
  }
  if (integration.last_error && integration.last_error_at) {
    return (
      <Alert
        variant="warning"
        title="RevenueCat rejected an update"
        description={
          <>
            {integration.last_error} (
            <FormattedDateTime
              datetime={integration.last_error_at}
              resolution="time"
            />
            )
          </>
        }
      />
    )
  }
  return null
}

const OrganizationRevenueCatSettings = ({ organization }: Props) => {
  const [apiKey, setApiKey] = useState('')
  const [isDisconnecting, setIsDisconnecting] = useState(false)
  const { data: integration, isLoading } = useRevenueCatIntegration(
    organization.id,
  )
  const connect = useConnectRevenueCat(organization.id)
  const disconnect = useDisconnectRevenueCat(organization.id)

  const save = async () => {
    const { error } = await connect.mutateAsync({ api_key: apiKey })
    if (error) {
      toast({
        title: 'Failed to connect RevenueCat',
        description: extractApiErrorMessage(error, 'Please try again.'),
      })
      return
    }
    setApiKey('')
    toast({ title: 'RevenueCat connected' })
  }

  const remove = async () => {
    const { error } = await disconnect.mutateAsync()
    if (error) {
      toast({
        title: 'Failed to disconnect RevenueCat',
        description: extractApiErrorMessage(error, 'Please try again.'),
      })
    }
  }

  return (
    <Box flexDirection="column" rowGap="l">
      {integration && <IntegrationAlert integration={integration} />}
      <SettingsGroup>
        <SettingsGroupItem
          title="API key"
          description="In RevenueCat, go to Web, add a web provider, choose Custom billing provider integration, then copy its secret API key."
          layout="stacked"
        >
          <Box flexDirection="column" gap="m" width="100%">
            <Box
              as="form"
              gap="s"
              alignItems="start"
              onSubmit={(e) => {
                e.preventDefault()
                save()
              }}
            >
              <Box flex={1} flexDirection="column">
                <Input
                  type="password"
                  autoComplete="off"
                  value={apiKey}
                  aria-label="RevenueCat API key"
                  placeholder={integration ? 'Replace the saved key' : 'sk_…'}
                  onChange={(e) => setApiKey(e.target.value)}
                />
              </Box>
              <Button
                type="submit"
                disabled={isLoading || apiKey.trim().length === 0}
                loading={connect.isPending}
              >
                {integration ? 'Replace' : 'Connect'}
              </Button>
            </Box>
            <Text variant="caption" color="muted">
              Customers are matched by external ID, which must be their
              RevenueCat App User ID. Customers without one are skipped. Use
              Polar product IDs as product identifiers in RevenueCat.
            </Text>
            <Text variant="caption" color="muted">
              Existing subscriptions are sent from their next payment.
            </Text>
          </Box>
        </SettingsGroupItem>
        {integration && (
          <SettingsGroupItem
            title="Disconnect"
            description="Stop sending subscriptions and purchases to RevenueCat."
          >
            <Button
              variant="secondary"
              type="button"
              onClick={() => setIsDisconnecting(true)}
              loading={disconnect.isPending}
            >
              Disconnect
            </Button>
          </SettingsGroupItem>
        )}
      </SettingsGroup>
      <ConfirmModal
        isShown={isDisconnecting}
        hide={() => setIsDisconnecting(false)}
        title="Disconnect RevenueCat"
        description="Renewals, cancellations and refunds will stop reaching RevenueCat, so your customers can lose access in your app."
        onConfirm={remove}
        destructive
        destructiveText="Disconnect"
      />
    </Box>
  )
}

export default OrganizationRevenueCatSettings
