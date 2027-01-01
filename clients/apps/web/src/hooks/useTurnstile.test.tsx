import { act, render } from '@testing-library/react'
import { useEffect } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useTurnstile } from './useTurnstile'

const capture = vi.hoisted(() => vi.fn())

vi.mock('@/hooks/posthog', () => ({
  usePostHog: () => ({ capture }),
}))

interface RenderOptions {
  callback?: (token: string) => void
  'error-callback'?: (errorCode: string) => void
  'expired-callback'?: () => void
  'timeout-callback'?: () => void
  'before-interactive-callback'?: () => void
  'after-interactive-callback'?: () => void
}

const WIDGET_ID = 'widget-1'

let renderOptions: RenderOptions
const turnstileMock = {
  render: vi.fn((_container: HTMLElement, options: RenderOptions) => {
    renderOptions = options
    return WIDGET_ID
  }),
  execute: vi.fn(),
  reset: vi.fn(),
  remove: vi.fn(),
}

type Turnstile = ReturnType<typeof useTurnstile>

let turnstile: Turnstile

const Harness = ({ startOnRender }: { startOnRender?: boolean }) => {
  const hook = useTurnstile('test-action', { startOnRender })
  const { containerRef } = hook
  useEffect(() => {
    turnstile = hook
  }, [hook])
  return <div ref={containerRef} />
}

beforeEach(() => {
  Object.assign(window, { turnstile: turnstileMock })
})

afterEach(() => {
  vi.clearAllMocks()
  Reflect.deleteProperty(window, 'turnstile')
})

describe('useTurnstile', () => {
  it('resolves with the token issued by the challenge', async () => {
    render(<Harness />)

    act(() => turnstile.execute())
    expect(turnstileMock.execute).toHaveBeenCalledTimes(1)

    act(() => renderOptions.callback!('token-1'))

    await expect(turnstile.getToken()).resolves.toEqual({
      type: 'token',
      token: 'token-1',
    })
    expect(turnstileMock.execute).toHaveBeenCalledTimes(1)
  })

  it('runs a fresh challenge after the token expires', async () => {
    render(<Harness />)

    act(() => turnstile.execute())
    act(() => renderOptions.callback!('token-1'))
    act(() => renderOptions['expired-callback']!())

    expect(turnstileMock.reset).toHaveBeenCalledWith(WIDGET_ID)

    const token = turnstile.getToken()
    expect(turnstileMock.execute).toHaveBeenCalledTimes(2)

    act(() => renderOptions.callback!('token-2'))
    await expect(token).resolves.toEqual({ type: 'token', token: 'token-2' })
  })

  it('fails a pending submit on error and re-arms for the next one', async () => {
    render(<Harness />)

    act(() => turnstile.execute())

    const failed = turnstile.getToken()
    act(() => renderOptions['error-callback']!('300030'))
    await expect(failed).resolves.toEqual({ type: 'failed' })
    expect(capture).toHaveBeenCalledExactlyOnceWith(
      'global:user:turnstile:fail',
      {
        action: 'test-action',
        reason: 'error',
        error_code: '300030',
        interactive: false,
        pending_submit: true,
      },
    )

    const token = turnstile.getToken()
    expect(turnstileMock.execute).toHaveBeenCalledTimes(2)

    act(() => renderOptions.callback!('token-2'))
    await expect(token).resolves.toEqual({ type: 'token', token: 'token-2' })
  })

  it('fails the submit when Turnstile throws, and recovers', async () => {
    render(<Harness />)
    turnstileMock.execute.mockImplementationOnce(() => {
      throw new Error('execute failed')
    })

    await expect(turnstile.getToken()).resolves.toEqual({ type: 'failed' })
    expect(capture).toHaveBeenCalledExactlyOnceWith(
      'global:user:turnstile:fail',
      {
        action: 'test-action',
        reason: 'error',
        error_code: null,
        interactive: false,
        pending_submit: true,
      },
    )

    const token = turnstile.getToken()
    act(() => renderOptions.callback!('token-2'))
    await expect(token).resolves.toEqual({ type: 'token', token: 'token-2' })
  })

  it.each([
    { reason: 'timeout', scriptLoaded: true, interactive: false },
    { reason: 'timeout', scriptLoaded: true, interactive: true },
    { reason: 'script_not_loaded', scriptLoaded: false, interactive: false },
  ])(
    'gives up after 15s and records $reason (interactive: $interactive)',
    async ({ reason, scriptLoaded, interactive }) => {
      vi.useFakeTimers()
      try {
        if (!scriptLoaded) {
          Reflect.deleteProperty(window, 'turnstile')
        }
        render(<Harness />)

        if (interactive) {
          act(() => turnstile.execute())
          act(() => renderOptions['before-interactive-callback']!())
          act(() => renderOptions['after-interactive-callback']!())
        }
        const token = turnstile.getToken()
        await act(async () => {
          vi.advanceTimersByTime(14999)
        })
        expect(capture).not.toHaveBeenCalled()
        await act(async () => {
          vi.advanceTimersByTime(1)
        })

        await expect(token).resolves.toEqual({ type: 'failed' })
        expect(capture).toHaveBeenCalledExactlyOnceWith(
          'global:user:turnstile:fail',
          {
            action: 'test-action',
            reason,
            error_code: null,
            interactive,
            pending_submit: true,
          },
        )
      } finally {
        vi.useRealTimers()
      }
    },
  )

  describe('when the challenge starts on render', () => {
    it('has a token ready without a focus', async () => {
      render(<Harness startOnRender />)
      expect(turnstileMock.execute).toHaveBeenCalledExactlyOnceWith(WIDGET_ID)

      act(() => turnstile.execute())
      act(() => renderOptions.callback!('token-1'))

      await expect(turnstile.getToken()).resolves.toEqual({
        type: 'token',
        token: 'token-1',
      })
      expect(turnstileMock.execute).toHaveBeenCalledTimes(1)
    })

    it('waits for the visitor before retrying a failed challenge', () => {
      render(<Harness startOnRender />)

      act(() => renderOptions['error-callback']!('600010'))
      expect(turnstileMock.execute).toHaveBeenCalledTimes(1)

      act(() => turnstile.execute())
      expect(turnstileMock.execute).toHaveBeenCalledTimes(2)
    })

    it('recovers when Turnstile throws', async () => {
      turnstileMock.execute.mockImplementationOnce(() => {
        throw new Error('execute failed')
      })
      render(<Harness startOnRender />)

      const token = turnstile.getToken()
      expect(turnstileMock.execute).toHaveBeenCalledTimes(2)
      act(() => renderOptions.callback!('token-1'))
      await expect(token).resolves.toEqual({ type: 'token', token: 'token-1' })
    })
  })

  it('records no timeout once the form is gone', async () => {
    vi.useFakeTimers()
    try {
      const { unmount } = render(<Harness />)

      void turnstile.getToken()
      unmount()
      await act(async () => {
        vi.advanceTimersByTime(15000)
      })

      expect(capture).not.toHaveBeenCalled()
    } finally {
      vi.useRealTimers()
    }
  })

  describe('when Cloudflare asks the visitor to tick the checkbox', () => {
    it.each(['before', 'after'])(
      'releases the submit when the checkbox shows %s it',
      async (order) => {
        render(<Harness />)
        act(() => turnstile.execute())

        let released: ReturnType<Turnstile['getToken']>
        if (order === 'before') {
          act(() => renderOptions['before-interactive-callback']!())
          released = turnstile.getToken()
        } else {
          released = turnstile.getToken()
          act(() => renderOptions['before-interactive-callback']!())
        }

        await expect(released).resolves.toEqual({
          type: 'interaction_required',
        })
        expect(turnstileMock.reset).not.toHaveBeenCalled()

        act(() => renderOptions['after-interactive-callback']!())
        act(() => renderOptions.callback!('token-1'))

        await expect(turnstile.getToken()).resolves.toEqual({
          type: 'token',
          token: 'token-1',
        })
        expect(turnstileMock.execute).toHaveBeenCalledTimes(1)
      },
    )

    it('keeps the checkbox past the 15s timeout', async () => {
      vi.useFakeTimers()
      try {
        render(<Harness />)

        void turnstile.getToken()
        act(() => renderOptions['before-interactive-callback']!())
        await act(async () => {
          vi.advanceTimersByTime(60000)
        })

        expect(turnstileMock.reset).not.toHaveBeenCalled()
        expect(capture).not.toHaveBeenCalled()
      } finally {
        vi.useRealTimers()
      }
    })

    it('runs a fresh challenge when the visitor never ticks it', async () => {
      render(<Harness />)

      act(() => turnstile.execute())
      act(() => renderOptions['before-interactive-callback']!())
      act(() => renderOptions['timeout-callback']!())

      expect(capture).toHaveBeenCalledExactlyOnceWith(
        'global:user:turnstile:fail',
        {
          action: 'test-action',
          reason: 'interaction_timeout',
          error_code: null,
          interactive: true,
          pending_submit: false,
        },
      )

      const token = turnstile.getToken()
      expect(turnstileMock.execute).toHaveBeenCalledTimes(2)
      act(() => renderOptions.callback!('token-2'))
      await expect(token).resolves.toEqual({ type: 'token', token: 'token-2' })
    })
  })
})
