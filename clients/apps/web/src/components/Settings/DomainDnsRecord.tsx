import { toast } from '@/components/Toast/use-toast'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import CopyToClipboardInput from '@polar-sh/ui/components/atoms/CopyToClipboardInput'

export const DomainDnsRecord = ({
  domain,
}: {
  domain: schemas['OrganizationDomain']
}) => (
  <Box flexDirection="column" rowGap="s">
    <Text fontSize={1} lineHeight="snug" fontWeight="medium">
      Name
    </Text>
    <CopyToClipboardInput
      value={domain.verification_record_name}
      ariaLabel="TXT record name"
      onCopy={() => toast({ title: 'Copied to clipboard' })}
      variant="mono"
    />
    <Text fontSize={1} lineHeight="snug" color="text-secondary">
      The record must resolve at exactly this name. Be aware: some DNS providers
      automatically add your domain to the name. If yours does, leave it out.
    </Text>
    <Text fontSize={1} lineHeight="snug" fontWeight="medium">
      Value
    </Text>
    <CopyToClipboardInput
      value={domain.verification_record_value ?? ''}
      ariaLabel="TXT record value"
      onCopy={() => toast({ title: 'Copied to clipboard' })}
      variant="mono"
    />
  </Box>
)
