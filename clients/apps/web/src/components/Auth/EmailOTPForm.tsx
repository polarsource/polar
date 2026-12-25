'use client'

import { RateLimitAlert } from '@/components/Auth/RateLimitAlert'
import { TurnstileChallenge } from '@/components/Auth/TurnstileChallenge'
import { useRateLimitCooldown } from '@/components/Auth/useRateLimitCooldown'
import { useAuthSessionStart, useEmailOTPRequest } from '@/hooks'
import { usePostHog, type EventName } from '@/hooks/posthog'
import { TURNSTILE_SCRIPT_URL, useTurnstile } from '@/hooks/useTurnstile'
import { setValidationErrors } from '@/utils/api/errors'
import { isValidationError, schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useRouter } from 'next/navigation'
import Script from 'next/script'
import { useState } from 'react'
import { SubmitHandler, useForm } from 'react-hook-form'

interface EmailOTPFormProps {
  authenticationSession: schemas['AuthenticationSession'] | null
  returnTo?: string
  signup?: boolean
  email?: string
  onCodeSent?: (email: string) => void
  onSubmitted?: () => void
}

const TURNSTILE_ACTION = 'turnstile-spin-v2'

const EmailOTPForm = ({
  authenticationSession,
  returnTo,
  signup,
  email = '',
  onCodeSent,
  onSubmitted,
}: EmailOTPFormProps) => {
  const form = useForm<{ email: string }>({
    defaultValues: {
      email,
    },
  })
  const { control, handleSubmit, setError } = form
  const [loading, setLoading] = useState(false)
  const cooldown = useRateLimitCooldown()
  const {
    containerRef: turnstileContainerRef,
    interactionRequired,
    render: renderTurnstile,
    execute: executeTurnstile,
    getToken: getTurnstileToken,
    reset: resetTurnstile,
  } = useTurnstile(TURNSTILE_ACTION)
  const authSessionStart = useAuthSessionStart()
  const emailOTPRequest = useEmailOTPRequest()
  const posthog = usePostHog()
  const router = useRouter()

  const onSubmit: SubmitHandler<{ email: string }> = async ({ email }) => {
    if (cooldown.isRateLimited) return
    onSubmitted?.()
    setLoading(true)
    try {
      const turnstileToken = await getTurnstileToken()
      if (!turnstileToken) {
        setError('email', {
          message: 'Verification failed. Please try again.',
        })
        return
      }

      let eventName: EventName = 'global:user:login:submit'
      if (signup) {
        eventName = 'global:user:signup:submit'
      }

      posthog.capture(eventName, {
        method: 'email_otp',
      })

      if (!authenticationSession) {
        const { response } = await authSessionStart.mutateAsync(returnTo)
        if (response.status === 429) {
          cooldown.start(response)
          return
        }
      }

      const { error, response } = await emailOTPRequest.mutateAsync({
        email,
        turnstileToken,
      })
      if (response.status === 429) {
        cooldown.start(response)
        return
      }
      if (error) {
        if ('error' in error && error.error === 'SSORequired') {
          window.location.assign(error.redirect_url)
          return
        }
        if (isValidationError(error.detail)) {
          setValidationErrors(error.detail, setError)
        } else if (error.detail) {
          setError('email', { message: error.detail })
        }
        return
      }

      if (onCodeSent) {
        onCodeSent(email)
        return
      }
      const urlSearchParams = new URLSearchParams({
        email,
        intent: signup ? 'signup' : 'login',
      })
      router.push(`/auth/email-otp?${urlSearchParams.toString()}`)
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
    <>
      <Script
        src={TURNSTILE_SCRIPT_URL}
        strategy="afterInteractive"
        onLoad={renderTurnstile}
        onReady={renderTurnstile}
      />
      <Form {...form}>
        <form
          className="flex w-full flex-col"
          onSubmit={handleSubmit(onSubmit)}
        >
          {cooldown.isRateLimited && (
            <Box marginBottom="m">
              <RateLimitAlert secondsLeft={cooldown.secondsLeft} />
            </Box>
          )}
          <FormField
            control={control}
            name="email"
            render={({ field }) => {
              return (
                <FormItem className="mb-2">
                  <FormControl>
                    <Input
                      type="email"
                      required
                      placeholder="Email"
                      autoComplete="off"
                      data-1p-ignore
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

          <Button
            type="submit"
            variant="secondary"
            fullWidth
            loading={loading}
            disabled={loading || cooldown.isRateLimited}
          >
            {signup ? 'Sign up with email' : 'Sign in with email'}
          </Button>
        </form>
      </Form>
    </>
  )
}

export default EmailOTPForm
