import { describe, expect, it } from 'vitest'
import { TIERS } from '../Pricing'
import { breakEven, cheapest, monthlyCost } from './fees'

const [starter, pro, growth, scale] = TIERS

describe('pricing fees', () => {
  it('matches the published break-even points against Starter', () => {
    expect(Math.round(breakEven(pro, starter))).toBe(1379)
    expect(Math.round(breakEven(growth, starter))).toBe(5634)
    expect(Math.round(breakEven(scale, starter))).toBe(19048)
  })

  it('adds the monthly fee, the share of sales and the fixed amount per order', () => {
    expect(monthlyCost(starter, 1000)).toBeCloseTo(62.5)
    expect(monthlyCost(pro, 1000)).toBeCloseTo(68)
  })

  it('picks the plan that costs least', () => {
    expect(cheapest(TIERS, 1000).name).toBe('Starter')
    expect(cheapest(TIERS, 5000).name).toBe('Pro')
    expect(cheapest(TIERS, 100000).name).toBe('Scale')
  })
})
