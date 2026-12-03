'use client'

import GetStartedButton from '@/components/Auth/GetStartedButton'
import {
  Alert,
  Button,
  Input,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Text,
  TextArea,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { FormField } from './FormField'
import {
  BILLING_PLATFORM_OPTIONS,
  isQualifyingVolume,
  MONTHLY_VOLUME_OPTIONS,
} from './salesOptions'

interface FormState {
  firstName: string
  lastName: string
  email: string
  company: string
  website: string
  monthlyVolume: string
  currentBillingPlatform: string
  polarOrgSlug: string
  message: string
}

const INITIAL: FormState = {
  firstName: '',
  lastName: '',
  email: '',
  company: '',
  website: '',
  monthlyVolume: '',
  currentBillingPlatform: '',
  polarOrgSlug: '',
  message: '',
}

type SubmitStatus = 'idle' | 'submitting' | 'success' | 'error'

export const SalesForm = () => {
  const [form, setForm] = useState<FormState>(INITIAL)
  const [status, setStatus] = useState<SubmitStatus>('idle')

  const set = (key: keyof FormState) => (value: string) =>
    setForm((s) => ({ ...s, [key]: value }))

  const isBelowThreshold =
    form.monthlyVolume !== '' && !isQualifyingVolume(form.monthlyVolume)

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
      onSubmit={async (e) => {
        e.preventDefault()
        setStatus('submitting')
        try {
          const res = await fetch('/api/contact/sales', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(form),
          })
          if (!res.ok) throw new Error(`Request failed: ${res.status}`)
          setStatus('success')
        } catch (err) {
          console.error('Sales contact submission failed:', err)
          setStatus('error')
        }
      }}
    >
      <FormField label="Monthly payment volume" htmlFor="monthlyVolume">
        <Select value={form.monthlyVolume} onValueChange={set('monthlyVolume')}>
          <SelectTrigger id="monthlyVolume">
            <SelectValue placeholder="Select..." />
          </SelectTrigger>
          <SelectContent>
            {MONTHLY_VOLUME_OPTIONS.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.value}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </FormField>

      {isBelowThreshold ? (
        <Alert
          title="Self-serve is the fastest way to start"
          description="At this volume you can be live today without talking to us. Create an organization, submit it for review and start selling. You can reach our team from the dashboard any time."
        />
      ) : (
        <>
          <Box
            display="grid"
            gridTemplateColumns={{ base: '1fr', md: 'repeat(2, 1fr)' }}
            gap="l"
          >
            <FormField label="First name" htmlFor="firstName">
              <Input
                id="firstName"
                value={form.firstName}
                onChange={(e) => set('firstName')(e.target.value)}
                required
              />
            </FormField>
            <FormField label="Last name" htmlFor="lastName">
              <Input
                id="lastName"
                value={form.lastName}
                onChange={(e) => set('lastName')(e.target.value)}
                required
              />
            </FormField>
          </Box>
          <FormField label="Work email" htmlFor="email">
            <Input
              id="email"
              type="email"
              value={form.email}
              onChange={(e) => set('email')(e.target.value)}
              placeholder="you@company.com"
              required
            />
          </FormField>
          <Box
            display="grid"
            gridTemplateColumns={{ base: '1fr', md: 'repeat(2, 1fr)' }}
            gap="l"
          >
            <FormField label="Company" htmlFor="company">
              <Input
                id="company"
                value={form.company}
                onChange={(e) => set('company')(e.target.value)}
                required
              />
            </FormField>
            <FormField label="Website" htmlFor="website">
              <Input
                id="website"
                value={form.website}
                onChange={(e) => set('website')(e.target.value)}
                placeholder="company.com"
                required
              />
            </FormField>
          </Box>
          <FormField label="Current billing platform" htmlFor="billingPlatform">
            <Select
              value={form.currentBillingPlatform}
              onValueChange={set('currentBillingPlatform')}
            >
              <SelectTrigger id="billingPlatform">
                <SelectValue placeholder="Select..." />
              </SelectTrigger>
              <SelectContent>
                {BILLING_PLATFORM_OPTIONS.map((option) => (
                  <SelectItem key={option} value={option}>
                    {option}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FormField>
          <FormField
            label="Polar organization slug, if you have one"
            htmlFor="polarOrgSlug"
          >
            <Input
              id="polarOrgSlug"
              value={form.polarOrgSlug}
              onChange={(e) => set('polarOrgSlug')(e.target.value)}
              placeholder="acme-inc"
            />
          </FormField>
          <FormField label="What would you like to discuss?" htmlFor="message">
            <TextArea
              id="message"
              rows={4}
              maxLength={2000}
              value={form.message}
              onChange={(e) => set('message')(e.target.value)}
              placeholder="Pricing, migration, usage-based billing, contract terms…"
              required
            />
          </FormField>
        </>
      )}

      {isBelowThreshold ? (
        <GetStartedButton size="lg" text="Create an organization" />
      ) : (
        <Button
          type="submit"
          size="lg"
          fullWidth
          loading={status === 'submitting'}
          disabled={status === 'submitting' || form.monthlyVolume === ''}
        >
          Contact sales
        </Button>
      )}
      {status === 'error' && (
        <Text variant="caption" color="danger">
          Something went wrong. Please try again.
        </Text>
      )}
    </Box>
  )
}
