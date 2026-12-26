import { Box } from '@/components/Shared/Box'
import { fontAssets } from '@/design-system/fonts'
import theme from '@/design-system/theme'
import { useScreenTracking } from '@/hooks/useScreenTracking'
import { SessionProvider } from '@/providers/SessionProvider'
import { posthog } from '@/utils/posthog'
import { dropDeviceConnectivityErrors } from '@/utils/sentry'
import { ExtensionStorage } from '@bacons/apple-targets'
import NetInfo from '@react-native-community/netinfo'
import * as Sentry from '@sentry/react-native'

import { ThemeProvider } from '@shopify/restyle'
import { onlineManager } from '@tanstack/react-query'
import { useFonts } from 'expo-font'
import { Slot } from 'expo-router'
import * as SplashScreen from 'expo-splash-screen'
import { PostHogProvider } from 'posthog-react-native'
import React, { useCallback, useEffect } from 'react'
import { AppState } from 'react-native'
import { GestureHandlerRootView } from 'react-native-gesture-handler'
import { SafeAreaProvider } from 'react-native-safe-area-context'

Sentry.init({
  dsn: 'https://3119a20edbb1d03021076301c21ea658@o4505046560538624.ingest.us.sentry.io/4510311296073728',

  enabled: !__DEV__,

  // Keeps IP addresses, cookies and user context out of events.
  // For more information, visit: https://docs.sentry.io/platforms/react-native/data-management/data-collected/
  sendDefaultPii: false,

  // Enable Logs
  enableLogs: true,

  // Configure Session Replay
  replaysSessionSampleRate: 0,
  replaysOnErrorSampleRate: 0,

  // Limit breadcrumb size to prevent JSI crashes from oversized payloads
  maxBreadcrumbs: 50,
  beforeBreadcrumb(breadcrumb) {
    if (breadcrumb.data) {
      const serialized = JSON.stringify(breadcrumb.data)
      if (serialized.length > 10_000) {
        breadcrumb.data = { truncated: true, originalLength: serialized.length }
      }
    }
    return breadcrumb
  },

  beforeSend: dropDeviceConnectivityErrors,

  // uncomment the line below to enable Spotlight (https://spotlightjs.com)
  // spotlight: __DEV__,
})

// Set the animation options. This is optional.
SplashScreen.setOptions({
  duration: 1000,
  fade: true,
})

// Keep the splash screen visible while we fetch resources
SplashScreen.preventAutoHideAsync()

onlineManager.setEventListener((setOnline) => {
  // oxlint-disable-next-line import/no-named-as-default-member
  return NetInfo.addEventListener((state) => {
    setOnline(!!state.isConnected)
  })
})

function ScreenTracking() {
  useScreenTracking()
  return null
}

export default Sentry.wrap(function RootLayout() {
  const [fontsLoaded] = useFonts(fontAssets)

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'background') {
        ExtensionStorage.reloadWidget()
      }
    })

    return () => subscription.remove()
  }, [])

  const onLayoutRootView = useCallback(() => {
    // This tells the splash screen to hide immediately! If we call this after
    // `setAppIsReady`, then we may see a blank screen while the app is
    // loading its initial state and rendering its first pixels. So instead,
    // we hide the splash screen once we know the root view has already
    // performed layout.
    SplashScreen.hide()
  }, [])

  if (!fontsLoaded) {
    return null
  }

  return (
    <PostHogProvider client={posthog} autocapture={{ captureScreens: false }}>
      <GestureHandlerRootView style={{ flex: 1 }}>
        <SafeAreaProvider>
          <ThemeProvider theme={theme}>
            <SessionProvider>
              <ScreenTracking />
              <Box
                flex={1}
                backgroundColor="background"
                onLayout={onLayoutRootView}
              >
                <Slot />
              </Box>
            </SessionProvider>
          </ThemeProvider>
        </SafeAreaProvider>
      </GestureHandlerRootView>
    </PostHogProvider>
  )
})
