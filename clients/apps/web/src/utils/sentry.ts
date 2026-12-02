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

export const isInjectedScriptError = (event: ErrorEvent): boolean => {
  const frames =
    event.exception?.values?.flatMap(
      (value) => value.stacktrace?.frames ?? [],
    ) ?? []

  return (
    frames.length > 0 &&
    frames.every(({ filename }) =>
      INJECTED_SCRIPTS.some((pattern) => filename && pattern.test(filename)),
    )
  )
}

const TRACES_SAMPLE_RATE = 0.1

const CHECKOUT_SPAN_NAME = /(^|\s)\/checkout(\/|$)/

export const tracesSampler: NonNullable<BrowserOptions['tracesSampler']> = ({
  name,
  inheritOrSampleWith,
}) =>
  CHECKOUT_SPAN_NAME.test(name) ? 0 : inheritOrSampleWith(TRACES_SAMPLE_RATE)
