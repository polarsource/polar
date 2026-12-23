'use client'

import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { useCustomerPortalSessionAuthenticate } from '@/hooks/queries/customerPortal'
import { setValidationErrors } from '@/utils/api/errors'
import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { getPortalSignInRedirect } from '@/utils/customerPortal'
import { schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import {
  InputOTP,
  InputOTPGroup,
  InputOTPSlot,
} from '@polar-sh/ui/components/atoms/InputOTP'
import { Box } from '@polar-sh/orbit/Box'
import { PortalText } from '@/components/CustomerPortal/PortalPrimitives'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import {
  RadioGroup,
  RadioGroupItem,
} from '@polar-sh/ui/components/ui/radio-group'
import { useForm, useWatch, useFormState } from 'react-hook-form'
import { PortalAuthHeader, PortalAuthShell } from '../PortalShell'

const ClientPage = ({
  organization,
  returnTo,
}: {
  organization: schemas['CustomerOrganization']
  returnTo?: string
}) => {
  const router = useRouter()
  const form = useForm<{ code: string }>({ defaultValues: { code: '' } })
  const [customers, setCustomers] = useState<
    schemas['CustomerSelectionOption'][]
  >([])
  const [selectedCustomerId, setSelectedCustomerId] = useState('')
  const { errors } = useFormState({ control: form.control })
  const { control, handleSubmit, setError } = form
  const sessionRequest = useCustomerPortalSessionAuthenticate(api)

  const code = useWatch({ control, name: 'code', defaultValue: '' })

  const requestURL = {
    pathname: `${getCustomerPortalPath(organization.slug)}/request`,
    query: returnTo ? { return_to: returnTo } : undefined,
  }

  const onSubmit = async (
    body:
      | schemas['CustomerSessionEmailOTPVerify']
      | schemas['CustomerSessionSelect'],
  ) => {
    const { data, error } = await sessionRequest.mutateAsync(body)

    if (error?.detail) {
      if (typeof error.detail === 'string') {
        setError('root', { message: error.detail })
      } else {
        setValidationErrors(error.detail, setError)
      }
      return
    }

    if (!data) {
      setError('root', { message: 'Invalid verification code' })
      return
    }

    if ('customers' in data) {
      form.reset()
      setCustomers(data.customers)
      return
    }

    // Drop everything cached before rendering the new session.
    getQueryClient().clear()

    const redirectURL = new URL(
      getPortalSignInRedirect(organization.slug, returnTo),
      window.location.origin,
    )
    redirectURL.searchParams.set('customer_session_token', data.token)
    router.push(redirectURL.toString())
  }

  if (customers.length > 0) {
    return (
      <PortalAuthShell organization={organization}>
        <PortalAuthHeader
          title="Select an account"
          description="Multiple accounts are associated with this email. Select the account you want to access."
        />
        <RadioGroup
          aria-label="Accounts"
          value={selectedCustomerId}
          onValueChange={setSelectedCustomerId}
          disabled={sessionRequest.isPending}
        >
          {customers.map((customer) => (
            <Box
              as="label"
              key={customer.id}
              htmlFor={customer.id}
              display="flex"
              alignItems="center"
              columnGap="m"
              padding="l"
              borderRadius="l"
              borderWidth={1}
              borderStyle="solid"
              borderColor="border-primary"
              backgroundColor={{
                base: 'background-primary',
                hover: 'background-secondary',
              }}
              cursor="pointer"
              transitionProperty="colors"
              transitionDuration="fast"
            >
              <RadioGroupItem value={customer.id} id={customer.id} />
              <Box as="span" flex={1} color="text-primary">
                {customer.name || 'Unnamed account'}
              </Box>
            </Box>
          ))}
        </RadioGroup>
        {errors.root && (
          <PortalText tone="danger">{errors.root.message}</PortalText>
        )}
        <Box alignItems="center" columnGap="l" justifyContent="end">
          <Link href={requestURL}>Back</Link>
          <Button
            size="lg"
            loading={sessionRequest.isPending}
            disabled={sessionRequest.isPending || !selectedCustomerId}
            onClick={() => onSubmit({ customer_id: selectedCustomerId })}
          >
            Continue
          </Button>
        </Box>
      </PortalAuthShell>
    )
  }

  return (
    <PortalAuthShell organization={organization}>
      <Box flexDirection="column" rowGap="xl">
        <PortalAuthHeader
          title="Check your email"
          description="Enter the verification code we sent to your email address."
        />
        <Form {...form}>
          <Box
            as="form"
            width="100%"
            flexDirection="column"
            rowGap="xl"
            onSubmit={handleSubmit(onSubmit)}
          >
            <FormField
              control={control}
              name="code"
              render={({ field }) => {
                return (
                  <FormItem>
                    <FormControl>
                      <InputOTP
                        maxLength={6}
                        pattern="^[a-zA-Z0-9]+$"
                        inputMode="text"
                        autoComplete="one-time-code"
                        {...field}
                        onChange={(value) =>
                          field.onChange(value.toUpperCase())
                        }
                      >
                        <InputOTPGroup>
                          {Array.from({ length: 6 }).map((_, index) => (
                            <InputOTPSlot
                              key={index}
                              index={index}
                              className="h-12 w-12 text-xl md:h-14 md:w-14"
                            />
                          ))}
                        </InputOTPGroup>
                      </InputOTP>
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )
              }}
            />

            {errors.root && (
              <PortalText tone="danger" className="text-sm">
                {errors.root.message}
              </PortalText>
            )}

            <Button
              type="submit"
              size="lg"
              loading={sessionRequest.isPending}
              disabled={sessionRequest.isPending || code.length !== 6}
            >
              Access my purchases
            </Button>

            <PortalText tone="secondary" className="text-sm">
              Didn&apos;t get a code?{' '}
              <Link href={requestURL} className="underline hover:no-underline">
                Request a new one
              </Link>
            </PortalText>
          </Box>
        </Form>
      </Box>
    </PortalAuthShell>
  )
}

export default ClientPage
