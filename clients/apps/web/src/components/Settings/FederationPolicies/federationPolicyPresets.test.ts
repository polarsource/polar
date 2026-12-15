import { expect, it } from 'vitest'
import { getFederationPolicyPreset } from './federationPolicyPresets'

it('matches a policy back to its provider by issuer', () => {
  expect(
    getFederationPolicyPreset('https://token.actions.githubusercontent.com')
      .value,
  ).toBe('github')
  expect(getFederationPolicyPreset('https://accounts.google.com').value).toBe(
    'google',
  )
  expect(
    getFederationPolicyPreset(
      'https://4f2c9a1e-7b3d-4e8f-9a6b-1c2d3e4f5a6b.tokens.sts.global.api.aws',
    ).value,
  ).toBe('aws')
  expect(getFederationPolicyPreset('https://oidc.vercel.com/acme').value).toBe(
    'vercel',
  )
  expect(
    getFederationPolicyPreset(
      'https://login.microsoftonline.com/4f2c9a1e-7b3d-4e8f-9a6b-1c2d3e4f5a6b/v2.0',
    ).value,
  ).toBe('azure')
  expect(getFederationPolicyPreset('https://oidc.example.com').value).toBe(
    'custom',
  )
  expect(
    getFederationPolicyPreset(
      'https://evil.example.com/.tokens.sts.global.api.aws',
    ).value,
  ).toBe('custom')
})
