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
  Exclude<FederationPolicyPreset['value'], 'vercel'>,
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
  azure: (
    audience,
  ) => `# On App Service and Functions, call $IDENTITY_ENDPOINT with X-IDENTITY-HEADER
ID_TOKEN=$(curl -sH "Metadata: true" \\
  "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=${encodeURIComponent(`api://${audience}`)}" \\
  | jq -r .access_token)`,
  custom: (audience) =>
    `ID_TOKEN="<an ID token from your provider, for audience ${audience}>"`,
}

const TOKEN_ENDPOINT = `${CONFIG.BASE_URL}/v1/oauth2/token`
const GRANT_TYPE = 'urn:ietf:params:oauth:grant-type:token-exchange'
const ID_TOKEN_TYPE = 'urn:ietf:params:oauth:token-type:id_token'

const getSnippet = (
  preset: FederationPolicyPreset,
  audience: string,
  resource: string,
) => {
  if (preset.value === 'vercel') {
    return {
      lang: 'typescript' as const,
      code: `// @vercel/oidc 4.0.0 or later
import { getVercelOidcToken } from '@vercel/oidc'

const response = await fetch(${JSON.stringify(TOKEN_ENDPOINT)}, {
  method: 'POST',
  body: new URLSearchParams({
    grant_type: ${JSON.stringify(GRANT_TYPE)},
    subject_token: await getVercelOidcToken({ audience: ${JSON.stringify(audience)} }),
    subject_token_type: ${JSON.stringify(ID_TOKEN_TYPE)},
    resource: ${JSON.stringify(resource)},
  }),
})
const { access_token: polarAccessToken } = await response.json()`,
    }
  }
  return {
    lang: 'bash' as const,
    code: `${ID_TOKEN_LINES[preset.value](audience)}
POLAR_ACCESS_TOKEN=$(curl -s ${TOKEN_ENDPOINT} \\
  -d grant_type=${GRANT_TYPE} \\
  -d subject_token=$ID_TOKEN \\
  -d subject_token_type=${ID_TOKEN_TYPE} \\
  -d resource=${resource} \\
  | jq -r .access_token)`,
  }
}

export const FEDERATION_POLICY_SNIPPET_HINT =
  'Run this in your workload, then send the access token as a Bearer token to the Polar API. It lasts an hour, and each ID token works once, so fetch a fresh one every time.'

export const FederationPolicySnippet = ({
  preset,
  policy,
  organizationId,
}: {
  preset: FederationPolicyPreset
  policy: schemas['FederationPolicy']
  organizationId: string
}) => {
  const { lang, code: snippet } = getSnippet(
    preset,
    policy.audience,
    `${CONFIG.BASE_URL}/v1/organizations/${organizationId}`,
  )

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
          <SyntaxHighlighterClient lang={lang} code={snippet} />
        </SyntaxHighlighterProvider>
      </div>
    </Box>
  )
}
