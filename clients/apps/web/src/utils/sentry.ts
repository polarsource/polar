import type { BrowserOptions, ErrorEvent, Exception } from '@sentry/nextjs'

const DENIED_KEYS = ['forwarded', '-ip', 'remote-', 'via', '-user']

// Sentry 11 collects cookies, bodies, user info and GenAI payloads unless told
// otherwise. This is the documented v10 default, which is what we had before.
export const dataCollection: BrowserOptions['dataCollection'] = {
  userInfo: false,
  cookies: false,
  httpHeaders: {
    request: { deny: DENIED_KEYS },
    response: { deny: DENIED_KEYS },
  },
  httpBodies: [],
  urlQueryParams: { deny: DENIED_KEYS },
  genAI: { inputs: false, outputs: false },
  databaseQueryData: false,
  queues: false,
  graphQL: { document: false, variables: false },
}

const INJECTED_SCRIPTS = [
  /^app:\/\/\/executors\//,
  /^app:\/\/\/frame_ant\//,
  /^app:\/\/\/inpage\.js/,
  /^app:\/\/\/userscript\.html/,
  /^app:\/\/\/scripts\/injectedScript\.js/,
  /_injected[^/]*\.js/,
  /^pptr:/,
]

// Sentry caps stacks at 50 frames. A capped stack has lost its outermost
// frames, so its first frame is not the browser API wrapper.
const SENTRY_STACK_LIMIT = 50
const OUR_BUNDLE = /^app:\/\/\/_next\//

// Sentry wraps callbacks passed to browser APIs, so in minified builds its
// wrapper is the outermost frame even when the callback was injected. Skip
// that frame only when it can be the wrapper: the stack is complete and the
// frame is in our own bundle, where the wrapper is compiled. Otherwise it may
// be our code calling the injected script, which we still want to report.
const stripSentryWrapperFrame = (value: Exception) => {
  const frames = value.stacktrace?.frames ?? []
  const outermost = frames[0]?.filename
  const isSentryWrapper =
    value.mechanism?.type.startsWith('auto.browser.browserapierrors.') &&
    frames.length < SENTRY_STACK_LIMIT &&
    outermost !== undefined &&
    OUR_BUNDLE.test(outermost)
  return isSentryWrapper ? frames.slice(1) : frames
}

export const isInjectedScriptError = (event: ErrorEvent): boolean => {
  const frames = event.exception?.values?.flatMap(stripSentryWrapperFrame) ?? []

  return (
    frames.length > 0 &&
    frames.every(({ filename }) =>
      INJECTED_SCRIPTS.some((pattern) => filename && pattern.test(filename)),
    )
  )
}

// PostHog and Next.js RSC requests. Both libraries catch their own failures.
const LIBRARY_REQUEST = /^https?:\/\/[^/]+\/ingest\/|[?&]_rsc=/

// Extensions that wrap window.fetch can leave a second promise unhandled when a
// request fails, even though the caller caught the failure. The stack still
// starts in our bundle, so isInjectedScriptError keeps it. Drop it only for
// library requests: our own API calls and server actions may really be unhandled.
export const isInjectedFetchWrapperRejection = (event: ErrorEvent): boolean => {
  const exception = event.exception?.values?.[0]
  const isWrapped = exception?.stacktrace?.frames?.some(({ filename }) =>
    INJECTED_SCRIPTS.some((pattern) => filename && pattern.test(filename)),
  )
  if (
    !isWrapped ||
    exception?.mechanism?.type !==
      'auto.browser.global_handlers.onunhandledrejection'
  ) {
    return false
  }

  const url: unknown = event.breadcrumbs?.findLast(
    ({ category, level }) => category === 'fetch' && level === 'error',
  )?.data?.url
  if (typeof url !== 'string' || !LIBRARY_REQUEST.test(url)) {
    return false
  }

  // Sentry appends the request host to the message. Requests can fail together,
  // so check that the breadcrumb is for the same host.
  const host = url.split('/')[2]
  return exception.value === `Failed to fetch (${host})`
}

// Firebase/Google API error rejected by the Coupert browser extension's own
// /token call; no Polar code produces this shape.
export const isExtensionTokenExpiredRejection = (
  event: ErrorEvent,
): boolean => {
  if (event.exception?.values?.[0]?.type !== 'UnhandledRejection') {
    return false
  }
  const serialized = event.extra?.__serialized__
  if (typeof serialized !== 'object' || serialized === null) {
    return false
  }
  const { code, message, status, ...rest } = serialized as Record<
    string,
    unknown
  >
  return (
    code === 400 &&
    message === 'TOKEN_EXPIRED' &&
    status === 'INVALID_ARGUMENT' &&
    Object.keys(rest).length === 0
  )
}
