type FederationPolicyPresetValue =
  | 'github'
  | 'vercel'
  | 'aws'
  | 'google'
  | 'azure'
  | 'custom'

export interface FederationPolicyPreset {
  value: FederationPolicyPresetValue
  label: string
  runs: string
  explainer: string
  issuer?: string
  issuerPattern?: RegExp
  issuerPatternMessage?: string
  issuerPlaceholder?: string
  issuerDescription?: string
  subjectLabel: string
  subjectPlaceholder: string
  subjectDescription?: string
  audience?: { placeholder: string; description: string }
}

export const FEDERATION_POLICY_PRESETS: FederationPolicyPreset[] = [
  {
    value: 'github',
    label: 'GitHub Actions',
    runs: 'CI/CD workflows',
    explainer:
      "GitHub Actions signs every workflow's ID token with one global issuer, so there's nothing to set up on GitHub. Your workflow only needs the id-token: write permission.",
    issuer: 'https://token.actions.githubusercontent.com',
    subjectLabel: 'Subject',
    subjectPlaceholder: 'repo:acme/app:environment:production',
    subjectDescription:
      'repo:OWNER/REPO:environment:NAME for a deployment environment, or repo:OWNER/REPO:ref:refs/heads/BRANCH for a branch.',
  },
  {
    value: 'vercel',
    label: 'Vercel',
    runs: 'Functions and builds',
    explainer:
      'Each Vercel team has its own issuer. Turn on OIDC federation in your project settings; your functions then fetch ID tokens with @vercel/oidc.',
    issuerPattern: /^https:\/\/oidc\.vercel\.com\/[a-z0-9-]+$/,
    issuerPatternMessage:
      'Enter https://oidc.vercel.com/ followed by your team slug',
    issuerPlaceholder: 'https://oidc.vercel.com/acme',
    issuerDescription: 'https://oidc.vercel.com/ followed by your team slug.',
    subjectLabel: 'Subject',
    subjectPlaceholder: 'owner:acme:project:storefront:environment:production',
    subjectDescription:
      'owner:TEAM:project:PROJECT:environment:ENVIRONMENT, where ENVIRONMENT is production, preview or development.',
  },
  {
    value: 'aws',
    label: 'AWS',
    runs: 'EC2, Lambda, ECS',
    explainer:
      'Each AWS account has its own issuer. Turn on outbound identity federation under IAM → Account settings, then paste the issuer URL it shows.',
    issuerPattern: /^https:\/\/[0-9a-f-]+\.tokens\.sts\.global\.api\.aws$/,
    issuerPatternMessage: 'Enter the issuer URL from IAM → Account settings',
    issuerPlaceholder: 'https://abc12345-….tokens.sts.global.api.aws',
    issuerDescription:
      'In IAM → Account settings, under outbound identity federation.',
    subjectLabel: 'IAM role ARN',
    subjectPlaceholder: 'arn:aws:iam::123456789012:role/billing-worker',
  },
  {
    value: 'google',
    label: 'Google Cloud',
    runs: 'GKE, Cloud Run, GCE',
    explainer:
      'Google signs ID tokens for every service account with one global issuer. Your workload fetches them from the metadata server.',
    issuer: 'https://accounts.google.com',
    subjectLabel: 'Service account ID',
    subjectPlaceholder: '112233445566778899000',
    subjectDescription:
      'The numeric unique ID of the service account your workload runs as, not its email.',
  },
  {
    value: 'azure',
    label: 'Azure',
    runs: 'VMs, App Service, Functions',
    explainer:
      "Managed identities get tokens from your tenant's issuer, and only for an app registration in that tenant. Register an app to stand for Polar, with requestedAccessTokenVersion set to 2.",
    issuerPattern:
      /^https:\/\/login\.microsoftonline\.com\/[0-9a-f-]{36}\/v2\.0$/,
    issuerPatternMessage:
      'Enter https://login.microsoftonline.com/TENANT_ID/v2.0',
    issuerPlaceholder: 'https://login.microsoftonline.com/TENANT_ID/v2.0',
    issuerDescription: 'Your tenant ID is on the Microsoft Entra ID overview.',
    subjectLabel: 'Managed identity object ID',
    subjectPlaceholder: '9f8e7d6c-1a2b-3c4d-5e6f-7a8b9c0d1e2f',
    subjectDescription:
      "The Object (principal) ID on the resource's Identity page, or on a user-assigned identity's overview.",
    audience: {
      placeholder: 'Application (client) ID',
      description:
        'The Application (client) ID of the app registration that stands for Polar.',
    },
  },
  {
    value: 'custom',
    label: 'Custom OIDC',
    runs: 'Bring your own issuer',
    explainer:
      'Any provider that publishes OIDC discovery works, such as a Kubernetes cluster or your own identity service. Its issuer must match the iss claim exactly.',
    issuerPlaceholder: 'https://oidc.example.com',
    issuerDescription: 'Must match the iss claim of your ID tokens exactly.',
    subjectLabel: 'Subject',
    subjectPlaceholder: 'system:serviceaccount:billing:worker',
    subjectDescription: 'Must match the sub claim of your ID tokens exactly.',
  },
]

export const getFederationPolicyPreset = (
  issuer: string,
): FederationPolicyPreset =>
  FEDERATION_POLICY_PRESETS.find(
    (preset) => preset.issuer === issuer || preset.issuerPattern?.test(issuer),
  ) ?? FEDERATION_POLICY_PRESETS[FEDERATION_POLICY_PRESETS.length - 1]
