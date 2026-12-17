'use client'

import { CopyButton } from '@/components/Events/CopyButton'
import {
  SyntaxHighlighterClient,
  SyntaxHighlighterProvider,
} from '@/components/SyntaxHighlighterShiki/SyntaxHighlighterClient'
import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { SegmentedControl, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import {
  FederationPolicyPreset,
  IS_HOSTED_API,
  POLAR_CLI_FLAG,
} from './federationPolicyPresets'

type Language = 'typescript' | 'python'
type Provider = FederationPolicyPreset['value']
type Policy = Pick<schemas['FederationPolicy'], 'organization_id' | 'audience'>

const providers = {
  github: {
    module: 'github-actions',
    ts: 'githubActions',
    py: 'GitHubActions',
  },
  vercel: {
    module: 'vercel',
    ts: 'vercel',
    py: 'Vercel',
    dependency: '@vercel/oidc',
  },
  aws: {
    module: 'aws',
    ts: 'aws',
    py: 'AWS',
    dependency: '@aws-sdk/client-sts',
  },
  google: {
    module: 'gcp',
    ts: 'gcp',
    py: 'GCP',
    dependency: 'google-auth-library',
  },
  cli: { module: 'polar-cli', ts: 'polarCLI', py: 'PolarCLI' },
}

const getSnippet = (provider: Provider, policy: Policy, language: Language) => {
  const sdk = provider === 'custom' ? undefined : providers[provider]
  const hasDependency = sdk && 'dependency' in sdk
  const audience =
    policy.audience === CONFIG.BASE_URL ? null : JSON.stringify(policy.audience)
  const organizationId = JSON.stringify(policy.organization_id)
  const baseUrl = IS_HOSTED_API ? null : JSON.stringify(CONFIG.BASE_URL)

  if (language === 'python') {
    return `# pip install ${hasDependency ? `'polar-sdk[${sdk.module}]'` : 'polar-sdk'}
from polar.auth import WorkloadIdentity
${sdk ? `from polar.auth.providers import ${sdk.py}` : 'from oidc import get_id_token'}
from polar.v2026_10 import Polar

identity = WorkloadIdentity(
    organization_id=${organizationId},${audience ? `\n    audience=${audience},` : ''}
    provider=${sdk ? `${sdk.py}()` : 'get_id_token'},
)
polar = Polar(identity${baseUrl ? `, base_url=${baseUrl}` : CONFIG.IS_SANDBOX ? ', environment="sandbox"' : ''})`
  }

  return `// npm install @polar-sh/sdk${hasDependency ? ` ${sdk.dependency}` : ''}
import { createPolar } from "@polar-sh/sdk/2026-10";
import { workloadIdentity } from "@polar-sh/sdk/auth";
${sdk ? `import { ${sdk.ts} } from "@polar-sh/sdk/auth/${sdk.module}";` : 'import { getIdToken } from "./oidc";'}

export const polar = createPolar({${baseUrl ? `\n  baseUrl: ${baseUrl},` : CONFIG.IS_SANDBOX ? '\n  environment: "sandbox",' : ''}
  accessToken: workloadIdentity({
    organizationId: ${organizationId},${audience ? `\n    audience: ${audience},` : ''}
    provider: ${sdk ? `${sdk.ts}()` : 'getIdToken'},
  }),
});`
}

export const FederationPolicySnippet = ({
  preset,
  policy,
}: {
  preset: FederationPolicyPreset
  policy: Policy
}) => {
  const [language, setLanguage] = useState<Language>('typescript')
  const snippet = getSnippet(preset.value, policy, language)

  return (
    <>
      <Text variant="caption" color="muted">
        {preset.value === 'cli' &&
          `Sign in with polar auth login ${POLAR_CLI_FLAG}. `}
        {preset.value === 'vercel' &&
          'Make API calls inside a request handler. '}
        {preset.value === 'custom' &&
          'Provide a function in your oidc module that takes an audience and returns a fresh ID token. '}
        Reuse this client in your backend. The SDK exchanges and renews access
        tokens automatically.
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
          gap="m"
          paddingHorizontal="l"
          paddingVertical="s"
          borderBottomWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
          backgroundColor="background-secondary"
        >
          <SegmentedControl<Language>
            options={[
              { value: 'typescript', label: 'TypeScript' },
              { value: 'python', label: 'Python' },
            ]}
            value={language}
            onChange={setLanguage}
          />
          <CopyButton value={snippet} label="Copy snippet" />
        </Box>
        <Box overflowX="auto" paddingHorizontal="l" paddingVertical="m">
          <SyntaxHighlighterProvider>
            <SyntaxHighlighterClient lang={language} code={snippet} />
          </SyntaxHighlighterProvider>
        </Box>
      </Box>
    </>
  )
}
