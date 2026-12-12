'use client'

import { RateLimitAlert } from '@/components/Auth/RateLimitAlert'
import { useRateLimitCooldown } from '@/components/Auth/useRateLimitCooldown'
import { useBackupCodesVerify } from '@/hooks'
import { setValidationErrors } from '@/utils/api/errors'
import { CONFIG } from '@/utils/config'
import { isValidationError } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useState } from 'react'
import { SubmitHandler, useForm } from 'react-hook-form'

const VerifyPage = () => {
  const form = useForm<{ code: string }>()
  const { control, handleSubmit, setError } = form
  const backupCodesVerify = useBackupCodesVerify()

  const [loading, setLoading] = useState(false)
  const cooldown = useRateLimitCooldown()
  const onSubmit: SubmitHandler<{ code: string }> = async ({ code }) => {
    if (cooldown.isRateLimited) return
    setLoading(true)
    try {
      const { error, response } = await backupCodesVerify.mutateAsync({ code })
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
              <FormItem className="w-full">
                <FormControl>
                  <Input
                    type="text"
                    placeholder="Backup code"
                    autoComplete="one-time-code"
                    className="text-center"
                    {...field}
                    autoFocus={true}
                  />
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
      </form>
    </Form>
  )
}

export default VerifyPage
