'use client'

import { usePostHog } from '@/hooks/posthog'
import { CONFIG } from '@/utils/config'
import { useCallback, useEffect, useRef } from 'react'

interface TurnstileRenderOptions {
  sitekey: string
  action: string
  appearance?: 'always' | 'execute' | 'interaction-only'
  execution?: 'render' | 'execute'
  size?: 'normal' | 'flexible' | 'compact'
  callback?: (token: string) => void
  'error-callback'?: (errorCode: string) => boolean
  'expired-callback'?: () => void
  'timeout-callback'?: () => void
  'before-interactive-callback'?: () => void
  'after-interactive-callback'?: () => void
}

interface TurnstileWindow extends Window {
  turnstile?: {
    remove: (widgetId: string) => void
    render: (container: HTMLElement, options: TurnstileRenderOptions) => string
    execute: (widgetId: string) => void
    reset: (widgetId: string) => void
  }
}

export const TURNSTILE_SCRIPT_URL =
  'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

// Cloudflare's invisible test sitekey always passes without showing a widget,
// and its dummy token verifies against the paired test secret (server
// .env.template), so local login works without the production secret.
// The env override serves deployments on domains outside the production
// sitekey's allowlist (e.g. *.vercel.app), paired with a matching secret.
const TURNSTILE_SITE_KEY =
  process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY ||
  (CONFIG.ENVIRONMENT === 'development'
    ? '1x00000000000000000000BB'
    : '0x4AAAAAAD7cBrbpX3kX8K9g')

// The challenge runs in the background, so a submit may land before a token
// exists. Give up rather than leaving the form spinning forever.
const TOKEN_TIMEOUT_MS = 15000

type TurnstileResult =
  | { type: 'token'; token: string }
  | { type: 'interaction_required' }
  | { type: 'failed' }

export const useTurnstile = (
  action: string,
  { startOnRender = false }: { startOnRender?: boolean } = {},
) => {
  const containerRef = useRef<HTMLDivElement>(null)
  const widgetIdRef = useRef<string | null>(null)
  const executedRef = useRef(false)
  const tokenRef = useRef<string | null>(null)
  const waitersRef = useRef<((result: TurnstileResult) => void)[]>([])
  const timeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined)
  const interactionRef = useRef<'none' | 'pending' | 'completed'>('none')
  const { capture } = usePostHog()

  const settle = useCallback((result: TurnstileResult) => {
    clearTimeout(timeoutRef.current)
    const waiters = waitersRef.current
    waitersRef.current = []
    for (const waiter of waiters) {
      waiter(result)
    }
  }, [])

  const reset = useCallback(() => {
    const turnstile = (window as TurnstileWindow).turnstile
    const widgetId = widgetIdRef.current
    tokenRef.current = null
    executedRef.current = false
    interactionRef.current = 'none'
    if (turnstile && widgetId) {
      turnstile.reset(widgetId)
    }
  }, [])

  // A failed challenge leaves the widget without a token and Turnstile doesn't
  // queue another execute on its own, so re-arm it for the next getToken()
  // instead of letting that one wait out the timeout.
  const fail = useCallback(
    (
      reason: 'error' | 'timeout' | 'script_not_loaded' | 'interaction_timeout',
      errorCode: string | null = null,
    ) => {
      capture('global:user:turnstile:fail', {
        action,
        reason,
        error_code: errorCode,
        interactive: interactionRef.current !== 'none',
        pending_submit: waitersRef.current.length > 0,
      })
      settle({ type: 'failed' })
      reset()
    },
    [action, capture, settle, reset],
  )

  const render = useCallback(() => {
    const turnstile = (window as TurnstileWindow).turnstile
    const container = containerRef.current
    if (!turnstile || !container || widgetIdRef.current) {
      return
    }

    widgetIdRef.current = turnstile.render(container, {
      sitekey: TURNSTILE_SITE_KEY,
      action,
      appearance: 'interaction-only',
      // Even with startOnRender we call execute() ourselves: with 'render',
      // the reset after a failure would restart the challenge in a loop.
      execution: 'execute',
      size: 'flexible',
      callback: (token) => {
        tokenRef.current = token
        settle({ type: 'token', token })
      },
      // Returning true tells Turnstile the error is handled, so it doesn't
      // rethrow it as an uncaught TurnstileError.
      'error-callback': (errorCode) => {
        fail('error', errorCode)
        return true
      },
      'expired-callback': reset,
      'timeout-callback': () => fail('interaction_timeout'),
      'before-interactive-callback': () => {
        interactionRef.current = 'pending'
        settle({ type: 'interaction_required' })
      },
      'after-interactive-callback': () => {
        interactionRef.current = 'completed'
      },
    })

    // A submit before the script loaded is already waiting on a token.
    if (startOnRender || waitersRef.current.length > 0) {
      executedRef.current = true
      try {
        turnstile.execute(widgetIdRef.current)
      } catch {
        fail('error')
      }
    }
  }, [action, startOnRender, settle, fail, reset])

  useEffect(() => {
    render()

    return () => {
      const turnstile = (window as TurnstileWindow).turnstile
      const widgetId = widgetIdRef.current
      if (turnstile && widgetId) {
        turnstile.remove(widgetId)
      }
      clearTimeout(timeoutRef.current)
      widgetIdRef.current = null
      executedRef.current = false
      interactionRef.current = 'none'
      tokenRef.current = null
      waitersRef.current = []
    }
  }, [render])

  // Kick off the deferred challenge. Safe to call repeatedly — it runs the
  // challenge only once per widget lifecycle.
  const execute = useCallback(() => {
    const turnstile = (window as TurnstileWindow).turnstile
    const widgetId = widgetIdRef.current
    if (!turnstile || !widgetId || executedRef.current) {
      return
    }
    executedRef.current = true
    turnstile.execute(widgetId)
  }, [])

  const getToken = useCallback(
    () =>
      new Promise<TurnstileResult>((resolve) => {
        if (tokenRef.current) {
          resolve({ type: 'token', token: tokenRef.current })
          return
        }
        if (interactionRef.current === 'pending') {
          resolve({ type: 'interaction_required' })
          return
        }

        waitersRef.current.push(resolve)
        clearTimeout(timeoutRef.current)
        timeoutRef.current = setTimeout(() => {
          const { turnstile } = window as TurnstileWindow
          fail(turnstile ? 'timeout' : 'script_not_loaded')
        }, TOKEN_TIMEOUT_MS)

        // Fallback: a submit without a prior focus (e.g. autofill) still needs
        // the challenge started, or getToken would wait out the timeout.
        try {
          execute()
        } catch {
          fail('error')
        }
      }),
    [execute, fail],
  )

  return { containerRef, render, execute, getToken, reset }
}
