import { expect, it } from 'vitest'
import { FEDERATION_POLICY_PRESETS } from './federationPolicyPresets'
import { describeSubject } from './federationPolicySubjects'

it.each([
  [
    'github',
    'repo:acme@1234/app@5678:environment:prod',
    'acme/app',
    ['prod environment'],
  ],
  ['github', 'repo:acme/app:ref:refs/heads/main', 'acme/app', ['main branch']],
  [
    'vercel',
    'owner:acme:project:storefront:environment:production',
    'storefront',
    ['acme', 'production'],
  ],
  [
    'aws',
    'arn:aws:iam::123456789012:role/service/billing-worker',
    'billing-worker',
    ['account 123456789012'],
  ],
] as const)(
  'describes the %s subject %s',
  (preset, subject, title, details) => {
    expect(describeSubject(preset, subject)).toEqual({ title, details })
  },
)

it('leaves a subject it cannot parse alone', () => {
  expect(describeSubject('github', 'repo:acme/app:pull_request')).toBeNull()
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
