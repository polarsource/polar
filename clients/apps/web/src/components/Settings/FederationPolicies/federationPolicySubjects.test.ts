import { expect, it } from 'vitest'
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
