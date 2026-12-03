'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useSearchParams } from 'next/navigation'
import { AudiencePicker } from './AudiencePicker'
import { parseAudience } from './audiences'
import { BuyerPanel } from './BuyerPanel'
import { MerchantPanel } from './MerchantPanel'
import { ProspectPanel } from './ProspectPanel'

export const ContactPage = () => {
  const searchParams = useSearchParams()
  const { audience, showSalesForm } = parseAudience(searchParams.get('for'))

  return (
    <Box
      width="100%"
      flexDirection="column"
      rowGap={{ base: '2xl', md: '4xl' }}
      paddingTop={{ base: 'm', md: '5xl' }}
      paddingBottom={{ base: '3xl', md: '5xl' }}
    >
      <Box display="block" maxWidth="32rem">
        <Text variant="heading-s" as="h1" wrap="balance">
          How can we help?
        </Text>
        <Text variant="heading-s" as="p" color="muted" wrap="balance">
          Tell us who you are and we&apos;ll point you to the fastest answer.
        </Text>
      </Box>

      <AudiencePicker selected={audience} />

      <Box flexDirection="column">
        {audience === 'buyer' && <BuyerPanel />}
        {audience === 'prospect' && (
          <ProspectPanel
            key={String(showSalesForm)}
            showSalesForm={showSalesForm}
          />
        )}
        {audience === 'merchant' && <MerchantPanel />}
      </Box>
    </Box>
  )
}
