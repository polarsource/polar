import { describe, expect, it } from 'vitest'
import {
  ALL_SCOPES,
  SCOPE_AREAS,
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

  it('keeps scopes outside the resources', () => {
    expect(toggleAccess(['openid'], [orders], 'read')).toEqual([
      'openid',
      'orders:read',
    ])
  })
})

describe('SCOPE_AREAS', () => {
  it('places every workload scope in exactly one area', () => {
    const placed = SCOPE_AREAS.flatMap((area) =>
      area.resources.flatMap((resource) =>
        [resource.read, resource.write].filter(Boolean),
      ),
    )
    expect(placed.sort()).toEqual([...ALL_SCOPES].sort())
  })
})
