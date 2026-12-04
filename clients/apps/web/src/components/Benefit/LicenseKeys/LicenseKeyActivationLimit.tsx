import { toast } from '@/components/Toast/use-toast'
import { useLicenseKeyUpdate } from '@/hooks/queries'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { Button, Input, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Pencil } from '@polar-sh/orbit/icons'
import { FormEvent, useState } from 'react'

export const LicenseKeyActivationLimit = ({
  licenseKey,
  limit,
}: {
  licenseKey: schemas['LicenseKeyWithActivations']
  limit: number
}) => {
  const [isEditing, setIsEditing] = useState(false)
  const [value, setValue] = useState(String(limit))
  const updateLicenseKey = useLicenseKeyUpdate(licenseKey.organization_id)

  const activeCount = licenseKey.activations.length
  const parsed = Number(value)
  const isValid = Number.isInteger(parsed) && parsed >= 1

  const startEditing = () => {
    setValue(String(limit))
    setIsEditing(true)
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (!isValid) {
      return
    }
    if (parsed === limit) {
      setIsEditing(false)
      return
    }
    const { error } = await updateLicenseKey.mutateAsync({
      id: licenseKey.id,
      body: { limit_activations: parsed, usage: licenseKey.usage },
    })
    if (error) {
      toast({
        title: 'Activation limit update failed',
        description: extractApiErrorMessage(error),
      })
      return
    }
    toast({
      title: 'Activation limit updated',
      description: `License key ending in ${licenseKey.display_key} now allows ${parsed} activations`,
    })
    setIsEditing(false)
  }

  if (!isEditing) {
    return (
      <Box alignItems="center" columnGap="s">
        <Text color="muted" tabularNums>
          {activeCount} of {limit} used
        </Text>
        <Button
          className="h-6 w-6"
          variant="ghost"
          size="icon"
          aria-label="Edit activation limit"
          onClick={startEditing}
        >
          <Pencil className="h-3 w-3" />
        </Button>
      </Box>
    )
  }

  return (
    <Box flexDirection="column" alignItems="end" rowGap="xs">
      <Box as="form" onSubmit={handleSubmit} alignItems="center" columnGap="s">
        <Text color="muted" tabularNums>
          {activeCount} of
        </Text>
        <Box width={72}>
          <Input
            type="number"
            min={1}
            step={1}
            autoFocus
            aria-label="Activation limit"
            className="h-8"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
        </Box>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          onClick={() => setIsEditing(false)}
        >
          Cancel
        </Button>
        <Button
          type="submit"
          size="sm"
          disabled={!isValid}
          loading={updateLicenseKey.isPending}
        >
          Save
        </Button>
      </Box>
      {isValid && parsed < activeCount && (
        <Text variant="caption" color="muted">
          Existing activations stay. New ones are blocked until fewer than{' '}
          {parsed} remain.
        </Text>
      )}
    </Box>
  )
}
