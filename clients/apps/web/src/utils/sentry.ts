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
  /^app:\/\/\/inpage\.js/,
  /^app:\/\/\/userscript\.html/,
  /^app:\/\/\/scripts\/injectedScript\.js/,
  /_injected[^/]*\.js/,
  /^pptr:/,
]

// Sentry wraps callbacks passed to browser APIs, so its wrapper is the
// outermost frame even when the callback was injected.
const stripSentryWrapperFrame = (value: Exception) => {
  const frames = value.stacktrace?.frames ?? []
  return value.mechanism?.type.startsWith('auto.browser.browserapierrors.')
    ? frames.slice(1)
    : frames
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
