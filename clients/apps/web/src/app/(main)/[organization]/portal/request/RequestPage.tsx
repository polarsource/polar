'use client'

import { TurnstileChallenge } from '@/components/Auth/TurnstileChallenge'
import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { useCustomerPortalSessionRequest } from '@/hooks/queries/customerPortal'
import { TURNSTILE_SCRIPT_URL, useTurnstile } from '@/hooks/useTurnstile'
import { setValidationErrors } from '@/utils/api/errors'
import { Alert, Button, Input } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useRouter } from 'next/navigation'
import Script from 'next/script'

import { api } from '@/utils/client'
import { isValidationError, schemas } from '@polar-sh/client'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useState } from 'react'
import { PortalAuthHeader, PortalAuthShell } from '../PortalShell'
import { useForm } from 'react-hook-form'

const TURNSTILE_ACTION = 'customer-portal-otp'

const ClientPage = ({
  organization,
  email,
  loggedOut = false,
  returnTo,
}: {
  organization: schemas['CustomerOrganization']
  email?: string
  loggedOut?: boolean
  returnTo?: string
}) => {
  const router = useRouter()
  const form = useForm<{ email: string }>({
    defaultValues: {
      email: email || '',
    },
  })
  const { control, handleSubmit, setError } = form
  const sessionRequest = useCustomerPortalSessionRequest(api, organization.id)
  const {
    containerRef: turnstileContainerRef,
    interactionRequired,
    render: renderTurnstile,
    execute: executeTurnstile,
    getToken: getTurnstileToken,
    reset: resetTurnstile,
  } = useTurnstile(TURNSTILE_ACTION)

  const [loading, setLoading] = useState(false)
  const onSubmit = async ({ email }: { email: string }) => {
    setLoading(true)
    try {
      const turnstileToken = await getTurnstileToken()
      if (!turnstileToken) {
        setError('email', {
          message: 'Verification failed. Please try again.',
        })
        return
      }

      const response = await sessionRequest.mutateAsync({
        email,
        turnstileToken,
      })

      if (response.error) {
        if (isValidationError(response.error.detail)) {
          setValidationErrors(response.error.detail, setError)
        } else if (response.error.detail) {
          setError('email', { message: response.error.detail })
        }
        return
      }
      const authenticateURL = new URL(
        `${getCustomerPortalPath(organization.slug)}/authenticate`,
        window.location.origin,
      )
      if (returnTo) {
        authenticateURL.searchParams.set('return_to', returnTo)
      }
      router.push(authenticateURL.toString())
    } catch {
      setError('email', {
        message: 'An unexpected error occurred. Please try again.',
      })
    } finally {
      resetTurnstile()
      setLoading(false)
    }
  }

  return (
    <PortalAuthShell organization={organization}>
      <Script
        src={TURNSTILE_SCRIPT_URL}
        strategy="afterInteractive"
        onLoad={renderTurnstile}
        onReady={renderTurnstile}
      />
      <Box flexDirection="column" rowGap="xl">
        <PortalAuthHeader
          title="Sign in"
          description="Enter your email address to access your purchases. We'll send you a verification code."
        />
        {loggedOut ? (
          <Alert
            variant="success"
            title="You have been logged out successfully"
          />
        ) : null}
        <Form {...form}>
          <Box
            as="form"
            width="100%"
            flexDirection="column"
            rowGap="l"
            onSubmit={handleSubmit(onSubmit)}
          >
            <Box flexDirection="column">
              <FormField
                control={control}
                name="email"
                rules={{
                  required: 'This field is required',
                }}
                render={({ field }) => {
                  return (
                    <FormItem>
                      <FormControl>
                        <Input
                          type="email"
                          required
                          placeholder="Email address"
                          autoComplete="email"
                          {...field}
                          readOnly={loading}
                          onFocus={executeTurnstile}
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )
                }}
              />
              <TurnstileChallenge
                containerRef={turnstileContainerRef}
                interactionRequired={interactionRequired}
              />
            </Box>
            <Button
              type="submit"
              size="lg"
              loading={loading}
              disabled={loading}
            >
              Access my purchases
            </Button>
          </Box>
        </Form>
      </Box>
    </PortalAuthShell>
  )
}

export default ClientPage
