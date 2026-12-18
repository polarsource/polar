import { useUpdateOrganization } from '@/hooks/queries'
import { useAutoSave } from '@/hooks/useAutoSave'
import { useURLValidation } from '@/hooks/useURLValidation'
import { setValidationErrors } from '@/utils/api/errors'
import {
  CircleCheck as CheckCircle,
  LoaderCircle as Loader2,
  TriangleAlert as AlertTriangle,
} from '@polar-sh/orbit/icons'
import { enums, isValidationError, schemas } from '@polar-sh/client'
import CopyToClipboardInput from '@polar-sh/ui/components/atoms/CopyToClipboardInput'
import CountryPicker from '@polar-sh/ui/components/atoms/CountryPicker'
import { Input } from '@polar-sh/orbit'
import {
  Form,
  FormControl,
  FormField,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import React, { useId } from 'react'
import { useForm, useFormContext, useWatch } from 'react-hook-form'
import { toast } from '../Toast/use-toast'
import {
  SupportEmailStatusIcon,
  SupportEmailVerifyPrompt,
} from '@/components/Finance/Account/sections/SupportEmailVerification'
import { WebsiteDomainVerifyPrompt } from '@/components/Finance/Account/sections/WebsiteDomainVerification'
import { OrganizationIdentityRow } from './OrganizationIdentityRow'
import { SettingsGroup, SettingsGroupItem } from './SettingsGroup'

interface OrganizationFieldProps {
  organization: schemas['Organization']
  readOnly: boolean
}

const CountryField = ({ readOnly }: { readOnly: boolean }) => {
  const { control } = useFormContext<schemas['OrganizationUpdate']>()
  const id = useId()

  return (
    <FormField
      control={control}
      name="country"
      render={({ field }) => (
        <div className="w-full">
          <label htmlFor={id} className="sr-only">
            Country
          </label>
          <CountryPicker
            id={id}
            allowedCountries={enums.addressInputCountryValues}
            value={(field.value as schemas['CountryAlpha2Input']) ?? undefined}
            onChange={field.onChange as (value: string) => void}
            placeholder="Select country"
            disabled={readOnly}
          />
          <FormMessage />
        </div>
      )}
    />
  )
}

const WebsiteField = ({ organization, readOnly }: OrganizationFieldProps) => {
  const { control } = useFormContext<schemas['OrganizationUpdate']>()
  const website = useWatch({ control, name: 'website' })
  const { status: urlStatus, validateURL } = useURLValidation({
    organizationId: organization.id,
  })

  return (
    <FormField
      control={control}
      name="website"
      rules={{
        required: 'Website is required',
        validate: (value) => {
          if (!value) return 'Website is required'
          if (!value.startsWith('https://')) {
            return 'Website must start with https://'
          }
          try {
            new URL(value)
            return true
          } catch {
            return 'Please enter a valid URL'
          }
        },
      }}
      render={({ field }) => (
        <div className="w-full space-y-2">
          <Input
            aria-label="Website"
            type="url"
            {...field}
            value={field.value || ''}
            disabled={readOnly}
            placeholder="https://acme.com"
            onChange={(e) => {
              let value = e.target.value
              if (value.startsWith('http://')) {
                value = value.replace('http://', 'https://')
              }
              const hasProtocol = value.startsWith('https://')
              const isTypingProtocol =
                'https://'.startsWith(value) || 'http://'.startsWith(value)
              if (!hasProtocol && !isTypingProtocol) {
                value = 'https://' + value
              }
              field.onChange(value)
            }}
            onBlur={(e) => {
              field.onBlur()
              validateURL(e.target.value)
            }}
            postSlot={
              urlStatus === 'validating' ? (
                <Loader2 className="h-4 w-4 animate-spin text-gray-400" />
              ) : urlStatus === 'valid' ? (
                <CheckCircle className="h-4 w-4 text-green-500" />
              ) : urlStatus === 'invalid' ? (
                <AlertTriangle className="h-4 w-4 text-amber-500" />
              ) : null
            }
          />
          <FormMessage />
          {urlStatus === 'invalid' && (
            <p className="text-xs text-amber-600">
              Website appears to be unreachable
            </p>
          )}
          {!readOnly && website === organization.website && (
            <WebsiteDomainVerifyPrompt organization={organization} />
          )}
        </div>
      )}
    />
  )
}

const SupportEmailField = ({
  organization,
  readOnly,
}: OrganizationFieldProps) => {
  const { control } = useFormContext<schemas['OrganizationUpdate']>()
  const email = useWatch({ control, name: 'email' })

  return (
    <FormField
      control={control}
      name="email"
      rules={{ required: 'Support email is required' }}
      render={({ field }) => (
        <div className="w-full space-y-2">
          <Input
            aria-label="Support email"
            type="email"
            {...field}
            disabled={readOnly}
            value={field.value || ''}
            placeholder="support@acme.com"
            postSlot={
              email === organization.email ? (
                <SupportEmailStatusIcon organization={organization} />
              ) : undefined
            }
          />
          <FormMessage />
          {!readOnly && email === organization.email && (
            <SupportEmailVerifyPrompt organization={organization} />
          )}
        </div>
      )}
    />
  )
}

interface OrganizationProfileSettingsProps {
  organization: schemas['Organization']
  readOnly: boolean
}

const OrganizationProfileSettings: React.FC<
  OrganizationProfileSettingsProps
> = ({ organization: _organization, readOnly }) => {
  const organization = _organization as schemas['Organization'] & {
    default_presentment_currency: schemas['PresentmentCurrency']
    country?: schemas['CountryAlpha2Input']
  }

  const form = useForm<schemas['OrganizationUpdate']>({
    defaultValues: {
      ...organization,
      name: organization.name ?? undefined,
      feature_settings: undefined,
    },
  })
  const { setError } = form

  const updateOrganization = useUpdateOrganization()

  const onSave = async (body: schemas['OrganizationUpdate']) => {
    const cleanedBody = {
      ...body,
      name: undefined,
      details: body.details
        ? {
            ...body.details,
            switching: !!body.details.switching_from,
            switching_from: body.details.switching_from || undefined,
          }
        : body.details,
    }

    const { data, error } = await updateOrganization.mutateAsync({
      id: organization.id,
      body: cleanedBody,
    })

    if (error) {
      const errorMessage = Array.isArray(error.detail)
        ? error.detail[0]?.msg ||
          'An error occurred while updating the organization'
        : typeof error.detail === 'string'
          ? error.detail
          : 'An error occurred while updating the organization'

      if (isValidationError(error.detail)) {
        setValidationErrors(error.detail, setError)
      } else {
        setError('root', { message: errorMessage })
      }

      toast({
        title: 'Organization Update Failed',
        description: errorMessage,
      })

      return
    }

    return {
      ...data,
      name: data.name ?? undefined,
      feature_settings: undefined,
      default_presentment_currency:
        data.default_presentment_currency as schemas['PresentmentCurrency'],
      country: data.country as schemas['CountryAlpha2Input'] | undefined,
    }
  }

  useAutoSave({
    form,
    onSave,
    delay: 1000,
  })

  return (
    <Form {...form}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
        }}
      >
        <SettingsGroup title="Profile">
          <OrganizationIdentityRow
            organization={organization}
            readOnly={readOnly}
          />
          <SettingsGroupItem
            title="Organization ID"
            description="Unique identifier for your organization"
          >
            <FormControl>
              <CopyToClipboardInput
                value={organization.id}
                variant="mono"
                onCopy={() => {
                  toast({
                    title: 'Copied To Clipboard',
                    description: `Organization ID was copied to clipboard`,
                  })
                }}
              />
            </FormControl>
          </SettingsGroupItem>
          <SettingsGroupItem
            title="Country"
            description="Where your organization is based"
          >
            <CountryField readOnly={readOnly} />
          </SettingsGroupItem>
          <SettingsGroupItem
            title="Website"
            description="Where customers can find you"
          >
            <WebsiteField organization={organization} readOnly={readOnly} />
          </SettingsGroupItem>
          <SettingsGroupItem
            title="Support email"
            description="Where customers and Polar can reach you"
          >
            <SupportEmailField
              organization={organization}
              readOnly={readOnly}
            />
          </SettingsGroupItem>
        </SettingsGroup>
      </form>
    </Form>
  )
}

export default OrganizationProfileSettings
