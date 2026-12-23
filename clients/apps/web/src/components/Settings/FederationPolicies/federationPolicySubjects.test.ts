import { expect, it } from 'vitest'
import {
  FEDERATION_POLICY_PRESETS,
  getFederationPolicyPreset,
} from './federationPolicyPresets'
import { describePolicy } from './federationPolicySubjects'

const GITHUB = 'https://token.actions.githubusercontent.com'
const VERCEL = 'https://oidc.vercel.com/acme'
const AWS = 'https://abc12345.tokens.sts.global.api.aws'
const CUSTOM = 'https://oidc.acme.com/prod'

it.each([
  [
    GITHUB,
    'repo:acme@1234/app@5678:environment:prod',
    'acme/app',
    ['GitHub Actions', 'prod environment'],
  ],
  [
    GITHUB,
    'repo:acme/app:ref:refs/heads/main',
    'acme/app',
    ['GitHub Actions', 'main branch'],
  ],
  [
    GITHUB,
    'repo:acme/app:pull_request',
    'acme/app',
    ['GitHub Actions', 'pull requests'],
  ],
  [
    GITHUB,
    'repository_owner:acme',
    'repository_owner:acme',
    ['GitHub Actions'],
  ],
  [
    VERCEL,
    'owner:acme:project:storefront:environment:production',
    'acme/storefront',
    ['Vercel', 'production environment'],
  ],
  [
    AWS,
    'arn:aws:iam::123456789012:role/service/billing-worker',
    'billing-worker',
    ['AWS', 'account 123456789012'],
  ],
  [
    CUSTOM,
    'system:serviceaccount:billing:exporter',
    'billing/exporter',
    ['Kubernetes', 'oidc.acme.com/prod'],
  ],
  [CUSTOM, 'worker-1', 'worker-1', ['oidc.acme.com/prod']],
])('describes a policy from %s for %s', (issuer, subject, title, details) => {
  expect(
    describePolicy(getFederationPolicyPreset(issuer), { issuer, subject }),
  ).toEqual({ title, details })
})

it('flags a CLI user outside the organization only once members are known', () => {
  const cli = FEDERATION_POLICY_PRESETS.find((p) => p.value === 'cli')!
  const policy = { issuer: cli.issuer!, subject: '7c1e5a90-42d8' }
  const member = { user_id: policy.subject, email: 'me@acme.com' }
  expect(describePolicy(cli, policy, [member]).title).toBe('me@acme.com')
  expect(describePolicy(cli, policy).details).toEqual(['Polar CLI'])
  expect(describePolicy(cli, policy, [])).toEqual({
    title: 'User 7c1e5a90-42d8',
    details: ['Polar CLI', 'not in this organization'],
  })
})

it.each([
  ['github', 'repo:acme@1234/app@5678:environment:prod', true],
  ['github', 'repo:acme/app:pull_request', true],
  ['github', 'repository_owner:acme', true],
  ['github', 'repo:https://github.com/acme/app:environment:prod', false],
  ['github', 'repo:app:environment:prod', false],
  ['aws', 'arn:aws:iam::123456789012:role/service/billing-worker', true],
  ['aws', 'arn:aws:sts::123456789012:assumed-role/worker/session', false],
  ['google', '112233445566778899000', true],
  ['google', 'worker@acme.iam.gserviceaccount.com', false],
] as const)('checks the format of the %s subject %s', (value, subject, ok) => {
  const preset = FEDERATION_POLICY_PRESETS.find((p) => p.value === value)
  expect(preset?.subjectPattern?.test(subject)).toBe(ok)
})
