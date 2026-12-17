import { PolarRateLimitError } from '@polar-sh/sdk'
import { afterEach, expect, test, vi } from 'vitest'

afterEach(() => {
  vi.useRealTimers()
  vi.resetModules()
})

test('Retry-After pauses retries and new platform requests', async () => {
  const { polarRequest } = await import('./rate-limit')
  vi.useFakeTimers()
  const send = vi
    .fn()
    .mockRejectedValueOnce(new PolarRateLimitError(429, 5))
    .mockResolvedValue('ok')
  const other = vi.fn().mockResolvedValue('other')
  const first = polarRequest(send)
  await vi.advanceTimersByTimeAsync(1000)
  const second = polarRequest(other)
  await vi.advanceTimersByTimeAsync(3999)
  expect(send).toHaveBeenCalledTimes(1)
  expect(other).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(1)
  expect(await Promise.all([first, second])).toEqual(['ok', 'other'])
})

test('limits retries without a header and propagates other errors immediately', async () => {
  const { polarRequest } = await import('./rate-limit')
  vi.useFakeTimers()
  const send = vi.fn().mockRejectedValue(new PolarRateLimitError(429))
  const failure = expect(polarRequest(send)).rejects.toBeInstanceOf(
    PolarRateLimitError,
  )
  await vi.advanceTimersByTimeAsync(3000)
  await failure
  expect(send).toHaveBeenCalledTimes(3)
  await vi.advanceTimersByTimeAsync(4000)
  const other = vi.fn().mockRejectedValue(new Error('offline'))
  await expect(polarRequest(other)).rejects.toThrow('offline')
  expect(other).toHaveBeenCalledTimes(1)
})
