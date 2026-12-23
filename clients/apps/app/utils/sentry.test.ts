import type { ErrorEvent } from '@sentry/react-native'
import { dropDeviceConnectivityErrors } from './sentry'

const UNKNOWN_HOST =
  'fetch failed: java.net.UnknownHostException: Unable to resolve host "api.polar.sh": No address associated with hostname'

const buildEvent = (
  value: string,
  { online, inForeground }: { online?: boolean; inForeground?: boolean },
): ErrorEvent => ({
  type: undefined,
  exception: { values: [{ type: 'Error', value }] },
  contexts: { app: { in_foreground: inForeground }, device: { online } },
})

describe('dropDeviceConnectivityErrors', () => {
  it.each([
    ['offline', { online: false, inForeground: true }],
    ['in the background', { online: true, inForeground: false }],
  ])('drops an unresolved host when the device is %s', (_, state) => {
    expect(
      dropDeviceConnectivityErrors(buildEvent(UNKNOWN_HOST, state)),
    ).toBeNull()
  })

  it('drops a lost iOS connection in the background', () => {
    const event = buildEvent(
      'fetch failed: UnexpectedException: The network connection was lost. (at ExpoModulesCore/Promise.swift:56)',
      { inForeground: false },
    )

    expect(dropDeviceConnectivityErrors(event)).toBeNull()
  })

  it.each([
    ['online in the foreground', { online: true, inForeground: true }],
    ['in an unknown state', {}],
  ])('keeps an unresolved host when the device is %s', (_, state) => {
    const event = buildEvent(UNKNOWN_HOST, state)

    expect(dropDeviceConnectivityErrors(event)).toBe(event)
  })

  it.each([
    'fetch failed: javax.net.ssl.SSLHandshakeException: connection closed',
    'fetch failed: javax.net.ssl.SSLHandshakeException: java.net.SocketException: Connection reset',
    "Call to function 'ExpoWebBrowser.openBrowserAsync' has been rejected.\n→ Caused by: No matching browser activity found",
  ])('keeps other errors while offline in the background: %s', (value) => {
    const event = buildEvent(value, { online: false, inForeground: false })

    expect(dropDeviceConnectivityErrors(event)).toBe(event)
  })
})
