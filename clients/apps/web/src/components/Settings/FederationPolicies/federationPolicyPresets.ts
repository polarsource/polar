import { CONFIG } from '@/utils/config'

type FederationPolicyPresetValue =
  | 'github'
  | 'vercel'
  | 'aws'
  | 'google'
  | 'cli'
  | 'custom'

const HOSTED_CLI_ENVIRONMENTS: Record<string, 'production' | 'sandbox'> = {
  'https://api.polar.sh': 'production',
  'https://sandbox-api.polar.sh': 'sandbox',
}

export const IS_HOSTED_API = CONFIG.BASE_URL in HOSTED_CLI_ENVIRONMENTS

export const POLAR_CLI_FLAG = `--${HOSTED_CLI_ENVIRONMENTS[CONFIG.BASE_URL] ?? 'local'}`

export const VERCEL_ISSUER_PREFIX = 'https://oidc.vercel.com/'

export interface FederationPolicyPreset {
  value: FederationPolicyPresetValue
  label: string
  runs: string
  explainer: string
  issuer?: string
  issuerPrefix?: string
  issuerPattern?: { value: RegExp; message: string }
  issuerPlaceholder?: string
  issuerDescription?: string
  subjectLabel: string
  subjectPlaceholder: string
  subjectDescription?: string
  subjectPattern?: { value: RegExp; message: string }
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
    subjectPlaceholder: 'repo:acme@1234/app@5678:environment:production',
    subjectDescription:
      'repo:OWNER@ID/REPO@ID:environment:NAME for a deployment environment, or repo:OWNER@ID/REPO@ID:ref:refs/heads/BRANCH for a branch. Repositories created before July 2026 use OWNER/REPO.',
    // Subjects customized on GitHub may not start with repo:, so those pass.
    subjectPattern: {
      value: /^(?!repo:)|^repo:[^\s/:@]+(@\d+)?\/[^\s/:@]+(@\d+)?(:|$)/,
      message: 'Use OWNER@ID/REPO@ID or OWNER/REPO, not a URL',
    },
  },
  {
    value: 'vercel',
    label: 'Vercel',
    runs: 'Functions and builds',
    explainer:
      'Each Vercel team has its own issuer. Set OIDC federation to Team in your project’s security settings.',
    issuerPrefix: VERCEL_ISSUER_PREFIX,
    issuerPattern: {
      value: /^https:\/\/oidc\.vercel\.com\/[a-z0-9-]+$/,
      message: 'The team slug is missing or invalid',
    },
    issuerPlaceholder: 'https://oidc.vercel.com/acme',
    issuerDescription: 'Add your Vercel team slug at the end.',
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
    issuerPattern: {
      value: /^https:\/\/[0-9a-f-]+\.tokens\.sts\.global\.api\.aws$/,
      message: 'Enter the issuer URL from IAM → Account settings',
    },
    issuerPlaceholder: 'https://abc12345-….tokens.sts.global.api.aws',
    issuerDescription:
      'In IAM → Account settings, under outbound identity federation.',
    subjectLabel: 'IAM role ARN',
    subjectPlaceholder: 'arn:aws:iam::123456789012:role/billing-worker',
    subjectPattern: {
      value: /^\s*arn:aws[a-z-]*:iam::\d{12}:role\/\S+\s*$/,
      message:
        'Enter a role ARN, like arn:aws:iam::123456789012:role/billing-worker',
    },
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
    subjectPattern: {
      value: /^\s*\d+\s*$/,
      message: 'Enter the numeric unique ID, not the email',
    },
  },
  {
    value: 'cli',
    label: 'Polar CLI',
    runs: 'Local development',
    explainer:
      'Use your saved Polar CLI session to authenticate your app during local development.',
    issuer: CONFIG.BASE_URL,
    subjectLabel: 'Polar user',
    subjectPlaceholder: 'Select a user',
    subjectDescription:
      'Apps they run locally can call Polar using their CLI login.',
    subjectPattern: {
      value: /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/,
      message: 'Enter a valid user ID',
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
    (preset) =>
      preset.issuer === issuer || preset.issuerPattern?.value.test(issuer),
  ) ?? FEDERATION_POLICY_PRESETS[FEDERATION_POLICY_PRESETS.length - 1]
