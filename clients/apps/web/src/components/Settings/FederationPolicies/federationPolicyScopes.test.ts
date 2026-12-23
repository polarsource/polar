import { describe, expect, it } from 'vitest'
import {
  ALL_SCOPES,
  formatScopes,
  ScopeResource,
  toggleAccess,
} from './federationPolicyScopes'

const orders: ScopeResource = {
  key: 'orders',
  label: 'Orders',
  read: 'orders:read',
  write: 'orders:write',
}
const payments: ScopeResource = {
  key: 'payments',
  label: 'Payments',
  read: 'payments:read',
}

describe('toggleAccess', () => {
  it('adds read along with write', () => {
    expect(toggleAccess([], [orders], 'write').sort()).toEqual([
      'orders:read',
      'orders:write',
    ])
  })

  it('drops write along with read', () => {
    expect(
      toggleAccess(['orders:read', 'orders:write'], [orders], 'read'),
    ).toEqual([])
  })

  it('keeps read when write is turned off', () => {
    expect(
      toggleAccess(['orders:read', 'orders:write'], [orders], 'write'),
    ).toEqual(['orders:read'])
  })

  it('turns an area on only where the access exists', () => {
    expect(toggleAccess([], [orders, payments], 'write').sort()).toEqual([
      'orders:read',
      'orders:write',
      'payments:read',
    ])
  })

  it('keeps scopes for other resources', () => {
    expect(toggleAccess(['payments:read'], [orders], 'read')).toEqual([
      'payments:read',
      'orders:read',
    ])
  })
})

it.each([
  ['All scopes', ALL_SCOPES],
  ['All read scopes', ALL_SCOPES.filter((scope) => scope.endsWith(':read'))],
  ['1 read scope', ['orders:read']],
  ['2 scopes', ['orders:read', 'orders:write']],
])('summarizes scopes as %s', (label, scopes) => {
  expect(formatScopes(scopes)).toBe(label)
})
