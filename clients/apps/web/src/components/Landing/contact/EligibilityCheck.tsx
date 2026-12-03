'use client'

import GetStartedButton from '@/components/Auth/GetStartedButton'
import {
  Alert,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Text,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { useState } from 'react'
import {
  ELIGIBILITY_CATEGORIES,
  EligibilityVerdict,
  VERDICT_COPY,
} from './eligibility'

const ALERT_VARIANT: Record<
  EligibilityVerdict,
  'success' | 'warning' | 'danger'
> = {
  supported: 'success',
  review: 'warning',
  unsupported: 'danger',
}

export const EligibilityCheck = () => {
  const [categoryValue, setCategoryValue] = useState('')
  const category = ELIGIBILITY_CATEGORIES.find(
    (option) => option.value === categoryValue,
  )

  return (
    <Box flexDirection="column" rowGap="l">
      <Box flexDirection="column" rowGap="s">
        <Text as="label" htmlFor="eligibility-category">
          What do you sell?
        </Text>
        <Select value={categoryValue} onValueChange={setCategoryValue}>
          <SelectTrigger id="eligibility-category">
            <SelectValue placeholder="Pick the closest match" />
          </SelectTrigger>
          <SelectContent>
            {ELIGIBILITY_CATEGORIES.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Box>

      {category && (
        <>
          <Alert
            variant={ALERT_VARIANT[category.verdict]}
            title={VERDICT_COPY[category.verdict].title}
            description={
              <>
                {VERDICT_COPY[category.verdict].description}
                {category.note && ` ${category.note}`}{' '}
                <Link
                  href="/legal/acceptable-use-policy"
                  className="underline"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Read the Acceptable Use Policy
                </Link>
                .
              </>
            }
          />
          {category.verdict !== 'unsupported' && (
            <Box alignItems="center" columnGap="l" flexWrap="wrap" rowGap="m">
              <GetStartedButton size="default" text="Create an organization" />
              <Text variant="caption" color="muted">
                Free to start. You only pay fees when you sell.
              </Text>
            </Box>
          )}
        </>
      )}

      <Text variant="caption" color="muted" wrap="pretty">
        Selling as an individual or from outside the US? Check{' '}
        <a
          href="https://polar.sh/docs/merchant-of-record/supported-countries"
          className="underline"
          target="_blank"
          rel="noopener noreferrer"
        >
          where Polar can pay you out
        </a>
        .
      </Text>
    </Box>
  )
}
