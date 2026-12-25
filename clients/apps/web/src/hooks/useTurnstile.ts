'use client'

import { usePostHog } from '@/hooks/posthog'
import { CONFIG } from '@/utils/config'
import { useCallback, useEffect, useRef, useState } from 'react'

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
// exists. Give up rather than leaving the form spinning forever, except while
// the visitor has a checkbox to tick: Turnstile times that out itself.
const TOKEN_TIMEOUT_MS = 60000

export const useTurnstile = (action: string) => {
  const containerRef = useRef<HTMLDivElement>(null)
  const widgetIdRef = useRef<string | null>(null)
  const executedRef = useRef(false)
  const tokenRef = useRef<string | null>(null)
  const waitersRef = useRef<((token: string | null) => void)[]>([])
  const timeoutRef = useRef<ReturnType<typeof setTimeout>>(undefined)
  const interactionRequiredRef = useRef(false)
  const [interactionRequired, setInteractionRequired] = useState(false)

  const updateInteractionRequired = useCallback((required: boolean) => {
    interactionRequiredRef.current = required
    setInteractionRequired(required)
  }, [])
  const interactiveRef = useRef(false)
  const { capture } = usePostHog()

  const captureFailure = useCallback(
    (
      reason: 'error' | 'timeout' | 'script_not_loaded' | 'interaction_timeout',
      errorCode: string | null = null,
    ) => {
      capture('global:user:turnstile:fail', {
        action,
        reason,
        error_code: errorCode,
        interactive: interactiveRef.current,
        pending_submit: waitersRef.current.length > 0,
      })
    },
    [action, capture],
  )

  const settleToken = useCallback((token: string | null) => {
    clearTimeout(timeoutRef.current)
    tokenRef.current = token
    const waiters = waitersRef.current
    waitersRef.current = []
    for (const waiter of waiters) {
      waiter(token)
    }
  }, [])

  const startTimeout = useCallback(() => {
    clearTimeout(timeoutRef.current)
    if (waitersRef.current.length > 0 && !interactionRequiredRef.current) {
      timeoutRef.current = setTimeout(() => {
        const { turnstile } = window as TurnstileWindow
        captureFailure(turnstile ? 'timeout' : 'script_not_loaded')
        settleToken(null)
      }, TOKEN_TIMEOUT_MS)
    }
  }, [captureFailure, settleToken])

  const reset = useCallback(() => {
    const turnstile = (window as TurnstileWindow).turnstile
    const widgetId = widgetIdRef.current
    tokenRef.current = null
    executedRef.current = false
    interactiveRef.current = false
    updateInteractionRequired(false)
    if (turnstile && widgetId) {
      turnstile.reset(widgetId)
    }
  }, [updateInteractionRequired])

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
      // Hold the challenge until execute() is called (on first email focus)
      // rather than running it eagerly at render.
      execution: 'execute',
      size: 'flexible',
      callback: settleToken,
      // A failed or expired challenge leaves the widget without a token and
      // Turnstile doesn't queue another execute on its own, so re-arm it for
      // the next getToken() instead of letting that one wait out the timeout.
      // Returning true tells Turnstile the error is handled, so it doesn't
      // rethrow it as an uncaught TurnstileError.
      'error-callback': (errorCode) => {
        captureFailure('error', errorCode)
        settleToken(null)
        reset()
        return true
      },
      'expired-callback': reset,
      'timeout-callback': () => {
        captureFailure('interaction_timeout')
        settleToken(null)
        reset()
      },
      'before-interactive-callback': () => {
        interactiveRef.current = true
        clearTimeout(timeoutRef.current)
        updateInteractionRequired(true)
      },
      'after-interactive-callback': () => {
        updateInteractionRequired(false)
        startTimeout()
      },
    })

    // A submit before the script loaded is already waiting on a token.
    if (waitersRef.current.length > 0) {
      executedRef.current = true
      turnstile.execute(widgetIdRef.current)
    }
  }, [
    action,
    captureFailure,
    settleToken,
    startTimeout,
    reset,
    updateInteractionRequired,
  ])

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
      interactiveRef.current = false
      interactionRequiredRef.current = false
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
      new Promise<string | null>((resolve) => {
        if (tokenRef.current) {
          resolve(tokenRef.current)
          return
        }

        // Fallback: a submit without a prior focus (e.g. autofill) still needs
        // the challenge started, or getToken would wait out the timeout.
        execute()

        waitersRef.current.push(resolve)
        startTimeout()
      }),
    [execute, startTimeout],
  )

  return {
    containerRef,
    interactionRequired,
    render,
    execute,
    getToken,
    reset,
  }
}
