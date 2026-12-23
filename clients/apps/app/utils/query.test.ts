import { QueryObserver } from '@tanstack/react-query'
import { AppState } from 'react-native'
import { queryClient } from './query'

const changeAppState = jest.mocked(AppState.addEventListener).mock.calls[0][1]

describe('queryClient', () => {
  beforeEach(() => {
    jest.useFakeTimers()
    queryClient.mount()
  })

  afterEach(() => {
    changeAppState('active')
    queryClient.clear()
    queryClient.unmount()
    jest.useRealTimers()
  })

  it.each(['background', 'inactive'] as const)(
    'waits for the foreground to retry instead of failing while %s',
    async (state) => {
      const queryFn = jest
        .fn()
        .mockRejectedValue(
          new Error(
            'fetch failed: java.net.UnknownHostException: Unable to resolve host "api.polar.sh": No address associated with hostname',
          ),
        )
      const observer = new QueryObserver(queryClient, {
        queryKey: ['organizations'],
        queryFn,
      })

      changeAppState(state)
      const unsubscribe = observer.subscribe(() => {})
      await jest.advanceTimersByTimeAsync(60_000)

      expect(observer.getCurrentResult().isError).toBe(false)
      expect(queryFn).toHaveBeenCalledTimes(1)

      queryFn.mockResolvedValue('organizations')
      changeAppState('active')
      await jest.advanceTimersByTimeAsync(0)

      expect(observer.getCurrentResult().data).toBe('organizations')
      unsubscribe()
    },
  )

  it('does not refetch stale queries when returning to the foreground', async () => {
    const queryFn = jest.fn().mockResolvedValue('organizations')
    const observer = new QueryObserver(queryClient, {
      queryKey: ['organizations'],
      queryFn,
    })
    const unsubscribe = observer.subscribe(() => {})
    await jest.advanceTimersByTimeAsync(120_000)

    changeAppState('background')
    changeAppState('active')
    await jest.advanceTimersByTimeAsync(0)

    expect(queryFn).toHaveBeenCalledTimes(1)
    unsubscribe()
  })
})
