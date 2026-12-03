'use client'

import GetStartedButton from '@/components/Auth/GetStartedButton'
import { TURNSTILE_SCRIPT_URL, useTurnstile } from '@/hooks/useTurnstile'
import { api } from '@/utils/client'
import {
  Alert,
  Button,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Text,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Script from 'next/script'
import { useState } from 'react'
import { FormField } from './FormField'
import { SalesFormFields, SalesFormValues } from './SalesFormFields'
import {
  isQualifyingVolume,
  MONTHLY_VOLUME_OPTIONS,
  MonthlyVolumeOption,
} from './salesOptions'

const TURNSTILE_ACTION = 'contact-sales'

const INITIAL: SalesFormValues = {
  firstName: '',
  lastName: '',
  email: '',
  company: '',
  website: '',
  currentBillingPlatform: '',
  polarOrganizationSlug: '',
  message: '',
}

type SubmitStatus = 'idle' | 'submitting' | 'success' | 'error'

export const SalesForm = () => {
  const [monthlyVolume, setMonthlyVolume] = useState<MonthlyVolumeOption | ''>(
    '',
  )
  const [values, setValues] = useState<SalesFormValues>(INITIAL)
  const [status, setStatus] = useState<SubmitStatus>('idle')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const {
    containerRef: turnstileContainerRef,
    render: renderTurnstile,
    execute: executeTurnstile,
    getToken: getTurnstileToken,
    reset: resetTurnstile,
  } = useTurnstile(TURNSTILE_ACTION)

  const isBelowThreshold =
    monthlyVolume !== '' && !isQualifyingVolume(monthlyVolume)

  if (status === 'success') {
    return (
      <Alert
        variant="success"
        title="Thanks, we’ve got it"
        description="Someone from our team will reply by email."
      />
    )
  }

  return (
    <Box
      as="form"
      flexDirection="column"
      rowGap="l"
      padding={{ base: 'xl', md: '3xl' }}
      backgroundColor="background-secondary"
      onFocus={executeTurnstile}
      onSubmit={async (e) => {
        e.preventDefault()
        if (!isQualifyingVolume(monthlyVolume)) return
        setStatus('submitting')
        setErrorMessage(null)
        try {
          const turnstileToken = await getTurnstileToken()
          if (!turnstileToken) {
            setErrorMessage('Verification failed. Please try again.')
            setStatus('error')
            return
          }
          const { error } = await api.POST('/v1/contact/sales', {
            body: {
              first_name: values.firstName,
              last_name: values.lastName,
              email: values.email,
              company: values.company,
              website: values.website,
              monthly_volume: monthlyVolume,
              current_billing_platform: values.currentBillingPlatform || null,
              polar_organization_slug: values.polarOrganizationSlug || null,
              message: values.message,
              turnstile_token: turnstileToken,
            },
          })
          if (error) {
            setErrorMessage(
              'We couldn’t send your message. Check the fields and try again.',
            )
            setStatus('error')
            return
          }
          setStatus('success')
        } catch {
          setErrorMessage('Something went wrong. Please try again.')
          setStatus('error')
        } finally {
          resetTurnstile()
        }
      }}
    >
      <Script
        src={TURNSTILE_SCRIPT_URL}
        strategy="afterInteractive"
        onLoad={renderTurnstile}
        onReady={renderTurnstile}
      />

      <FormField label="Monthly payment volume" htmlFor="monthlyVolume">
        <Select
          value={monthlyVolume}
          onValueChange={(value) =>
            setMonthlyVolume(value as MonthlyVolumeOption)
          }
        >
          <SelectTrigger id="monthlyVolume">
            <SelectValue placeholder="Select..." />
          </SelectTrigger>
          <SelectContent>
            {MONTHLY_VOLUME_OPTIONS.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </FormField>

      {isBelowThreshold ? (
        <>
          <Alert
            title="Self-serve is the fastest way to start"
            description="At this volume you can be live today without talking to us. Create an organization, submit it for review and start selling. You can reach our team from the dashboard any time."
          />
          <GetStartedButton size="lg" text="Create an organization" />
        </>
      ) : (
        <>
          <SalesFormFields
            values={values}
            onChange={(key, value) =>
              setValues((s) => ({ ...s, [key]: value }))
            }
          />
          <div ref={turnstileContainerRef} />
          <Button
            type="submit"
            size="lg"
            fullWidth
            loading={status === 'submitting'}
            disabled={status === 'submitting' || monthlyVolume === ''}
          >
            Contact sales
          </Button>
          {errorMessage && (
            <Text variant="caption" color="danger">
              {errorMessage}
            </Text>
          )}
        </>
      )}
    </Box>
  )
}
