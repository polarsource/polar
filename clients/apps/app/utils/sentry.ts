import type { ErrorEvent } from '@sentry/react-native'

const CONNECTIVITY_ERROR =
  /java\.net\.(UnknownHost|Connect|Socket|SocketTimeout)Exception|The network connection was lost|The Internet connection appears to be offline|A server with the specified hostname could not be found|Could not connect to the server|The request timed out/
const TLS_ERROR = /javax\.net\.ssl\./

// Connectivity errors from an online device in the foreground are kept: they
// are how an API, DNS or CDN outage would show up.
export const dropDeviceConnectivityErrors = (
  event: ErrorEvent,
): ErrorEvent | null => {
  const isOffline = event.contexts?.device?.online === false
  const isInBackground = event.contexts?.app?.in_foreground === false
  const isConnectivityError = event.exception?.values?.some(
    ({ value = '' }) =>
      CONNECTIVITY_ERROR.test(value) && !TLS_ERROR.test(value),
  )

  return isConnectivityError && (isOffline || isInBackground) ? null : event
}
