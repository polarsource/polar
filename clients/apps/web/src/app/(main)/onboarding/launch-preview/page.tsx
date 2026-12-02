'use client'

// TEMPORARY: plays the end of onboarding without creating an organization,
// to tune the launch. Development only; remove before merging.

import { LaunchSequence } from '@/components/Onboarding/LaunchSequence'
import { OnboardingShell } from '@/components/Onboarding/OnboardingShell'
import {
  LAUNCH_END_MS,
  LAUNCH_STATUSES,
} from '@/components/Onboarding/ProductDetailsStep'
import { Button, Text } from '@polar-sh/orbit'
import { notFound } from 'next/navigation'
import { useEffect, useState } from 'react'

// How long the stand-in for creating the organization takes.
const CREATE_MS = 2200

export default function Page() {
  if (process.env.NODE_ENV !== 'development') notFound()

  const [launch, setLaunch] = useState<
    'idle' | 'creating' | 'created' | 'ending'
  >('idle')
  // Each run gets a fresh sequence.
  const [run, setRun] = useState(0)

  useEffect(() => {
    if (launch === 'creating') {
      const timeout = setTimeout(() => setLaunch('created'), CREATE_MS)
      return () => clearTimeout(timeout)
    }
    // Where the real flow goes to the dashboard, this holds on the empty
    // window a moment and comes back.
    if (launch === 'ending') {
      const timeout = setTimeout(() => setLaunch('idle'), LAUNCH_END_MS + 1200)
      return () => clearTimeout(timeout)
    }
  }, [launch])

  return (
    <OnboardingShell
      title="Product Details"
      subtitle="Launch preview. Nothing is created."
      step="product"
      actions={
        <Button
          onClick={() => {
            setRun((count) => count + 1)
            setLaunch('creating')
          }}
        >
          Launch Dashboard
        </Button>
      }
      launchEnding={launch === 'ending'}
      launch={
        launch === 'idle' ? undefined : (
          <LaunchSequence
            key={run}
            statuses={LAUNCH_STATUSES}
            ready={launch === 'created' || launch === 'ending'}
            onDone={() => setLaunch('ending')}
          />
        )
      }
    >
      <Text color="muted">
        Launch plays the sequence, then returns here instead of going to the
        dashboard.
      </Text>
    </OnboardingShell>
  )
}
