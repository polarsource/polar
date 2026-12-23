import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { FederationPolicySubjectInput } from './FederationPolicySubjectInput'
import { getFederationPolicyPreset } from './federationPolicyPresets'

const github = getFederationPolicyPreset(
  'https://token.actions.githubusercontent.com',
)

it('reads a saved GitHub branch subject back into its fields', () => {
  render(
    <FederationPolicySubjectInput
      preset={github}
      issuer={github.issuer!}
      value="repo:acme/app:ref:refs/heads/main"
      onChange={vi.fn()}
    />,
  )
  expect(screen.getByLabelText('Repository')).toHaveProperty(
    'value',
    'acme/app',
  )
  expect(screen.getByLabelText('Branch')).toHaveProperty('value', 'main')
})

it('builds the GitHub subject only once both fields are filled', () => {
  const onChange = vi.fn()
  render(
    <FederationPolicySubjectInput
      preset={github}
      issuer={github.issuer!}
      value=""
      onChange={onChange}
    />,
  )
  fireEvent.change(screen.getByLabelText('Repository'), {
    target: { value: 'acme/app' },
  })
  expect(onChange).toHaveBeenLastCalledWith('')
  fireEvent.change(screen.getByLabelText('Environment'), {
    target: { value: 'production' },
  })
  expect(onChange).toHaveBeenLastCalledWith(
    'repo:acme/app:environment:production',
  )
})

it('reads a subject with immutable owner and repository IDs', () => {
  render(
    <FederationPolicySubjectInput
      preset={github}
      issuer={github.issuer!}
      value="repo:acme@1234/app@5678:environment:production"
      onChange={vi.fn()}
    />,
  )
  expect(screen.getByLabelText('Repository')).toHaveProperty(
    'value',
    'acme@1234/app@5678',
  )
  expect(screen.getByLabelText('Environment')).toHaveProperty(
    'value',
    'production',
  )
})

it('reads a saved Vercel subject with a custom environment', () => {
  const issuer = 'https://oidc.vercel.com/acme'
  render(
    <FederationPolicySubjectInput
      preset={getFederationPolicyPreset(issuer)}
      issuer={issuer}
      value="owner:acme:project:storefront:environment:staging"
      onChange={vi.fn()}
    />,
  )
  expect(screen.getByLabelText('Project')).toHaveValue('storefront')
  expect(screen.getByLabelText('Environment slug')).toHaveValue('staging')
})
