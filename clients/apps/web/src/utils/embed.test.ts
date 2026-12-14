import { describe, expect, it } from 'vitest'
import { isDarkEmbedRequestPath } from './embed'

describe('isDarkEmbedRequestPath', () => {
  it.each([
    ['/checkout/polar_c_1?embed=true&theme=dark', true],
    ['/checkout/polar_c_1/confirmation?theme=dark&embed=true', true],
    ['/checkout/polar_c_1?embed=true&theme=light', false],
    ['/checkout/polar_c_1?embed=true', false],
    ['/checkout/polar_c_1?theme=dark', false],
    ['/checkout/polar_c_1', false],
    [null, false],
  ])('%s -> %s', (requestPath, expected) => {
    expect(isDarkEmbedRequestPath(requestPath)).toBe(expected)
  })
})
