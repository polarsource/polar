import type { BrowserOptions, ErrorEvent } from '@sentry/nextjs'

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
  /_injected[^/]*\.js/,
]

const getFrames = (event: ErrorEvent) =>
  event.exception?.values?.flatMap((value) => value.stacktrace?.frames ?? []) ??
  []

export const isInjectedScriptError = (event: ErrorEvent): boolean => {
  const frames = getFrames(event)

  return (
    frames.length > 0 &&
    frames.every(({ filename }) =>
      INJECTED_SCRIPTS.some((pattern) => filename && pattern.test(filename)),
    )
  )
}

// Chrome and the Google app on iOS run their own scripts in the page, which
// WebKit attributes to the page URL instead of a script file. Our code always
// runs from a script file, so a stack overflow with no such frame is theirs.
export const isWebViewStackOverflow = (event: ErrorEvent): boolean => {
  const frames = getFrames(event)

  return (
    /Maximum call stack size exceeded/i.test(
      event.exception?.values?.[0]?.value ?? '',
    ) &&
    frames.length > 0 &&
    frames.every(({ filename }) => filename && !/\.m?js(\?|$)/.test(filename))
  )
}
