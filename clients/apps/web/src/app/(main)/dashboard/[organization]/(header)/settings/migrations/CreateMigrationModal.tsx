import { useCreateMerchantMigration } from '@/hooks/queries/merchantMigrations'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import {
  Alert,
  Button,
  InlineModalHeader,
  Input,
  SegmentedControl,
  Text,
  Heading,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { ConnectGuide } from './ConnectGuide'
import { LemonSqueezyConnectForm } from './LemonSqueezyConnectForm'
import { SourceMark } from './SourceMark'
import {
  CONNECTABLE_SOURCES,
  ConnectableSource,
  SOURCE_LABELS,
} from './sources'
import {
  parseMissingStripeScopes,
  stripeKeyError,
  stripeKeyPlaceholder,
} from './stripeKey'

const CONNECT_FALLBACK = 'Please check the API key and try again.'

export function CreateMigrationModal({
  organizationId,
  onCreated,
  onClose,
}: {
  organizationId: string
  onCreated: (migration: schemas['MerchantMigration']) => void
  onClose: () => void
}) {
  const [source, setSource] = useState<ConnectableSource>(
    CONNECTABLE_SOURCES[0],
  )
  const [apiKey, setApiKey] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [missingResources, setMissingResources] = useState<string[]>([])
  const createMigration = useCreateMerchantMigration(organizationId)
  const keyError = stripeKeyError(apiKey)

  const create = async () => {
    if (keyError || !apiKey.trim()) {
      return
    }
    setError(null)
    setMissingResources([])
    try {
      const result = await createMigration.mutateAsync({
        organization_id: organizationId,
        source_platform: 'stripe',
        api_key: apiKey.trim(),
      })
      if (result.data) {
        onCreated(result.data)
        return
      }
      const apiError = result.error ?? {}
      setMissingResources(parseMissingStripeScopes(apiError))
      setError(
        extractApiErrorMessage(apiError, CONNECT_FALLBACK).trim() ||
          CONNECT_FALLBACK,
      )
    } catch {
      setError('Something went wrong. Please try again.')
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    create()
  }

  return (
    <>
      <InlineModalHeader hide={onClose}>
        <Heading level={2} size="xxs">
          New migration
        </Heading>
      </InlineModalHeader>

      <Box paddingHorizontal="2xl" paddingBottom="xl">
        <SegmentedControl
          variant="tabs"
          value={source}
          onChange={setSource}
          options={CONNECTABLE_SOURCES.map((value) => ({
            value,
            label: SOURCE_LABELS[value],
          }))}
        />
      </Box>

      <Box
        alignItems="center"
        columnGap="s"
        paddingHorizontal="2xl"
        paddingBottom="xl"
      >
        <SourceMark source={source} size={28} />
        <Text fontWeight="medium" as="h3">
          {SOURCE_LABELS[source]}
        </Text>
      </Box>

      {source === 'lemon_squeezy' ? (
        <Box flexDirection="column" paddingHorizontal="2xl" paddingBottom="2xl">
          <LemonSqueezyConnectForm
            organizationId={organizationId}
            onCreated={onCreated}
          />
        </Box>
      ) : (
        <Box
          as="form"
          onSubmit={handleSubmit}
          flexDirection="column"
          rowGap="xl"
          paddingHorizontal="2xl"
          paddingBottom="2xl"
        >
          <Text color="text-secondary">
            Connect Stripe with a restricted API key so Polar can read your
            billing. Nothing in Stripe changes until you approve each step.
          </Text>

          <ConnectGuide missingResources={missingResources} />

          <Box flexDirection="column" rowGap="xs">
            <Input
              type="password"
              placeholder={stripeKeyPlaceholder()}
              value={apiKey}
              aria-invalid={keyError !== null}
              onChange={(e) => {
                setApiKey(e.target.value)
                setError(null)
                setMissingResources([])
              }}
            />
            {keyError ? (
              <Text
                fontSize={1}
                lineHeight="snug"
                color="text-danger"
                role="alert"
              >
                {keyError}
              </Text>
            ) : null}
          </Box>

          {error && !keyError ? (
            <Alert
              variant="danger"
              title={
                missingResources.length > 0
                  ? 'This key is missing permissions'
                  : "We couldn't connect this account"
              }
              description={error}
            />
          ) : null}

          <Button
            type="submit"
            disabled={
              !apiKey.trim() || keyError !== null || createMigration.isPending
            }
            loading={createMigration.isPending}
            fullWidth
          >
            Validate &amp; create migration
          </Button>
        </Box>
      )}
    </>
  )
}
