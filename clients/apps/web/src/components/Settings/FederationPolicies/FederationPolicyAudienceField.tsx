'use client'

import { schemas } from '@polar-sh/client'
import { Button, Input } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useState } from 'react'
import { Control } from 'react-hook-form'

export const FederationPolicyAudienceField = ({
  control,
  initiallyShown,
}: {
  control: Control<schemas['FederationPolicyCreate']>
  initiallyShown: boolean
}) => {
  const [shown, setShown] = useState(initiallyShown)

  if (!shown) {
    return (
      <Box alignSelf="start">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => setShown(true)}
        >
          Use a custom audience
        </Button>
      </Box>
    )
  }

  return (
    <FormField
      control={control}
      name="audience"
      rules={{ required: 'Enter an audience' }}
      render={({ field }) => (
        <FormItem>
          <FormLabel>Audience</FormLabel>
          <FormControl>
            <Input {...field} autoComplete="off" spellCheck={false} />
          </FormControl>
          <FormDescription>
            Request your ID tokens for this audience. Defaults to the Polar API
            URL.
          </FormDescription>
          <FormMessage />
        </FormItem>
      )}
    />
  )
}
