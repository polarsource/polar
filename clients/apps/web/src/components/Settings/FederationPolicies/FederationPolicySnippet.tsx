'use client'

import { CopyButton } from '@/components/Events/CopyButton'
import {
  SyntaxHighlighterClient,
  SyntaxHighlighterProvider,
} from '@/components/SyntaxHighlighterShiki/SyntaxHighlighterClient'
import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { FederationPolicyPreset } from './federationPolicyPresets'

const ID_TOKEN_LINES: Record<FederationPolicyPreset['value'], string> = {
  aws: `ID_TOKEN=$(aws sts get-web-identity-token --audience AUDIENCE \\
  --signing-algorithm RS256 --query WebIdentityToken --output text)`,
  github: `# permissions: id-token: write
ID_TOKEN=$(curl -sH "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \\
  "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=AUDIENCE" | jq -r .value)`,
  google: `ID_TOKEN=$(curl -sH "Metadata-Flavor: Google" \\
  "http://metadata/computeMetadata/v1/instance/service-accounts/default/identity?audience=AUDIENCE")`,
  custom: `ID_TOKEN=<an ID token from your provider, for audience AUDIENCE>`,
}

export const FederationPolicySnippet = ({
  preset,
  policy,
  organizationId,
}: {
  preset: FederationPolicyPreset
  policy: schemas['FederationPolicy']
  organizationId: string
}) => {
  const snippet = `${ID_TOKEN_LINES[preset.value].replaceAll('AUDIENCE', policy.audience)}
curl ${CONFIG.BASE_URL}/v1/oauth2/token \\
  -d grant_type=urn:ietf:params:oauth:grant-type:token-exchange \\
  -d subject_token=$ID_TOKEN \\
  -d subject_token_type=urn:ietf:params:oauth:token-type:id_token \\
  -d resource=${CONFIG.BASE_URL}/v1/organizations/${organizationId}`

  return (
    <Box flexDirection="column" gap="l">
      <Text color="muted">
        Run this in your workload to get a Polar access token. It lasts an hour,
        and each ID token works once, so fetch a fresh one every time.
      </Text>
      <Box
        flexDirection="column"
        borderRadius="l"
        borderWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
        overflow="hidden"
      >
        <Box
          alignItems="center"
          justifyContent="between"
          paddingHorizontal="l"
          paddingVertical="m"
        >
          <Text variant="caption" color="muted">
            {preset.label}
          </Text>
          <CopyButton value={snippet} label="Copy snippet" />
        </Box>
        <div className="overflow-x-auto px-4 pb-4 font-mono text-[13px] leading-relaxed">
          <SyntaxHighlighterProvider>
            <SyntaxHighlighterClient lang="bash" code={snippet} />
          </SyntaxHighlighterProvider>
        </div>
      </Box>
    </Box>
  )
}
