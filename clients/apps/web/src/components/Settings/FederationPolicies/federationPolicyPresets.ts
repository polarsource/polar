type FederationPolicyPresetValue = 'aws' | 'github' | 'google' | 'custom'

export interface FederationPolicyPreset {
  value: FederationPolicyPresetValue
  label: string
  shortLabel: string
  issuer?: string
  issuerPattern?: RegExp
  issuerPlaceholder?: string
  issuerDescription?: string
  subjectLabel: string
  subjectPlaceholder: string
  subjectDescription?: string
}

export const FEDERATION_POLICY_PRESETS: FederationPolicyPreset[] = [
  {
    value: 'aws',
    label: 'AWS',
    shortLabel: 'AWS',
    issuerPattern: /^https:\/\/[0-9a-f-]+\.tokens\.sts\.global\.api\.aws$/,
    issuerPlaceholder: 'https://abc12345-….tokens.sts.global.api.aws',
    issuerDescription:
      'In IAM → Account settings, under outbound identity federation.',
    subjectLabel: 'IAM role ARN',
    subjectPlaceholder: 'arn:aws:iam::123456789012:role/billing-worker',
  },
  {
    value: 'github',
    label: 'GitHub Actions',
    shortLabel: 'GitHub',
    issuer: 'https://token.actions.githubusercontent.com',
    subjectLabel: 'Subject',
    subjectPlaceholder: 'repo:acme/app:environment:production',
    subjectDescription:
      'repo:OWNER/REPO:environment:NAME for a deployment environment, or repo:OWNER/REPO:ref:refs/heads/BRANCH for a branch.',
  },
  {
    value: 'google',
    label: 'Google Cloud',
    shortLabel: 'Google Cloud',
    issuer: 'https://accounts.google.com',
    subjectLabel: 'Service account ID',
    subjectPlaceholder: '112233445566778899000',
    subjectDescription:
      'The numeric unique ID of the service account your workload runs as, not its email.',
  },
  {
    value: 'custom',
    label: 'Other OIDC provider',
    shortLabel: 'Other OIDC',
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
