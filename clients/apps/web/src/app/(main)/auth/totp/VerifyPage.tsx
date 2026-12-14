'use client'

import Link from 'next/link'
import { RateLimitAlert } from '@/components/Auth/RateLimitAlert'
import { useRateLimitCooldown } from '@/components/Auth/useRateLimitCooldown'
import { useTOTPVerify } from '@/hooks'
import { setValidationErrors } from '@/utils/api/errors'
import { CONFIG } from '@/utils/config'
import { isValidationError } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import {
  InputOTP,
  InputOTPGroup,
  InputOTPSlot,
} from '@polar-sh/ui/components/atoms/InputOTP'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useRef, useState } from 'react'
import { SubmitHandler, useForm } from 'react-hook-form'

const VerifyPage = () => {
  const form = useForm<{ code: string }>()
  const { control, handleSubmit, setError } = form
  const totpVerify = useTOTPVerify()

  const [loading, setLoading] = useState(false)
  const cooldown = useRateLimitCooldown()
  const submittingRef = useRef(false)
  const onSubmit: SubmitHandler<{ code: string }> = async ({ code }) => {
    if (cooldown.isRateLimited) return
    if (submittingRef.current) return
    submittingRef.current = true
    setLoading(true)
    try {
      const { error, response } = await totpVerify.mutateAsync(code)
      if (response.status === 429) {
        cooldown.start(response)
        return
      }
      if (error) {
        if (isValidationError(error.detail)) {
          setValidationErrors(error.detail, setError)
        } else if (error.detail) {
          setError('code', { message: error.detail })
        }
        return
      }
      window.location.assign(`${CONFIG.FRONTEND_BASE_URL}/auth`)
    } catch {
      setError('code', {
        message: 'An unexpected error occurred. Please try again.',
      })
    } finally {
      setLoading(false)
      submittingRef.current = false
    }
  }

  return (
    <Form {...form}>
      <form
        className="flex w-full flex-col items-center gap-y-6"
        onSubmit={handleSubmit(onSubmit)}
      >
        {cooldown.isRateLimited && (
          <RateLimitAlert secondsLeft={cooldown.secondsLeft} />
        )}
        <FormField
          control={control}
          name="code"
          render={({ field }) => {
            return (
              <FormItem>
                <FormControl>
                  <InputOTP
                    maxLength={6}
                    minLength={6}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    {...field}
                    autoFocus={true}
                    onChange={field.onChange}
                    onComplete={handleSubmit(onSubmit)}
                  >
                    <InputOTPGroup>
                      {Array.from({ length: 6 }).map((_, index) => (
                        <InputOTPSlot
                          key={index}
                          index={index}
                          className="dark:border-polar-600 h-12 w-12 border-gray-300 text-xl md:h-16 md:w-16 md:text-2xl"
                        />
                      ))}
                    </InputOTPGroup>
                  </InputOTP>
                </FormControl>
                <FormMessage className="text-center" />
              </FormItem>
            )
          }}
        />
        <Button
          type="submit"
          size="lg"
          className="w-full"
          loading={loading}
          disabled={cooldown.isRateLimited}
        >
          Sign in
          {CONFIG.IS_SANDBOX && ' to Sandbox'}
        </Button>
        <div className="mt-4 text-center">
          <Link
            href="/auth/backup-codes"
            className="dark:text-polar-300 text-sm text-gray-600 hover:underline"
          >
            Use a backup code instead
          </Link>
        </div>
      </form>
    </Form>
  )
}

export default VerifyPage
