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

const ID_TOKEN_LINES: Record<
  FederationPolicyPreset['value'],
  (audience: string) => string
> = {
  aws: (audience) => `ID_TOKEN=$(aws sts get-web-identity-token \\
  --audience '${audience.replaceAll("'", "'\\''")}' \\
  --signing-algorithm RS256 --query WebIdentityToken --output text)`,
  github: (audience) => `# permissions: id-token: write
ID_TOKEN=$(curl -sH "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \\
  "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=${encodeURIComponent(audience)}" | jq -r .value)`,
  google: (audience) => `ID_TOKEN=$(curl -sH "Metadata-Flavor: Google" \\
  "http://metadata/computeMetadata/v1/instance/service-accounts/default/identity?audience=${encodeURIComponent(audience)}")`,
  custom: (audience) =>
    `ID_TOKEN="<an ID token from your provider, for audience ${audience}>"`,
}

export const FEDERATION_POLICY_SNIPPET_HINT =
  'Run this in your workload, then send $POLAR_ACCESS_TOKEN as a Bearer token to the Polar API. It lasts an hour, and each ID token works once, so fetch a fresh one every time.'

export const FederationPolicySnippet = ({
  preset,
  policy,
  organizationId,
}: {
  preset: FederationPolicyPreset
  policy: schemas['FederationPolicy']
  organizationId: string
}) => {
  const snippet = `${ID_TOKEN_LINES[preset.value](policy.audience)}
POLAR_ACCESS_TOKEN=$(curl -s ${CONFIG.BASE_URL}/v1/oauth2/token \\
  -d grant_type=urn:ietf:params:oauth:grant-type:token-exchange \\
  -d subject_token=$ID_TOKEN \\
  -d subject_token_type=urn:ietf:params:oauth:token-type:id_token \\
  -d resource=${CONFIG.BASE_URL}/v1/organizations/${organizationId} \\
  | jq -r .access_token)`

  return (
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
        gap="m"
        paddingHorizontal="l"
        paddingVertical="s"
        borderBottomWidth={1}
        borderStyle="solid"
        borderColor="border-secondary"
        backgroundColor="background-secondary"
      >
        <Text variant="caption" color="muted">
          {preset.label}
        </Text>
        <CopyButton value={snippet} label="Copy snippet" />
      </Box>
      <div className="px-4 py-3 font-mono text-xs leading-relaxed [&_pre]:break-all [&_pre]:whitespace-pre-wrap">
        <SyntaxHighlighterProvider>
          <SyntaxHighlighterClient lang="bash" code={snippet} />
        </SyntaxHighlighterProvider>
      </div>
    </Box>
  )
}
