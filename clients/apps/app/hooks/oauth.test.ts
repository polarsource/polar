import * as Sentry from '@sentry/react-native'
import type { AuthSessionResult } from 'expo-auth-session'
import { exchangeCodeAsync } from 'expo-auth-session'
import { useOAuth } from './oauth'

const mockPromptAsync = jest.fn<Promise<AuthSessionResult>, [unknown]>()
const mockSetSession = jest.fn()

jest.mock('@sentry/react-native', () => ({
  captureMessage: jest.fn(),
  captureException: jest.fn(),
}))

jest.mock('expo-auth-session', () => ({
  exchangeCodeAsync: jest.fn(),
  makeRedirectUri: jest.fn(() => 'polar://oauth/callback'),
  useAuthRequest: jest.fn(() => [
    { codeVerifier: 'verifier' },
    null,
    mockPromptAsync,
  ]),
}))

jest.mock('expo-web-browser', () => ({
  maybeCompleteAuthSession: jest.fn(),
  warmUpAsync: jest.fn(),
  coolDownAsync: jest.fn(),
}))

jest.mock('react', () => ({
  ...jest.requireActual('react'),
  useEffect: jest.fn(),
}))

jest.mock('@/auth/oauthConfig', () => ({
  CLIENT_ID: 'client-id',
  discovery: {},
  scopes: [],
}))

jest.mock('@/providers/SessionProvider', () => ({
  useSession: () => ({ setSession: mockSetSession }),
}))

describe('useOAuth authenticate', () => {
  beforeEach(() => {
    jest.clearAllMocks()
  })

  it.each(['cancel', 'dismiss'] as const)(
    'does not report a user-initiated %s to Sentry',
    async (type) => {
      mockPromptAsync.mockResolvedValue({ type })

      await useOAuth().authenticate()

      expect(Sentry.captureMessage).not.toHaveBeenCalled()
      expect(Sentry.captureException).not.toHaveBeenCalled()
      expect(exchangeCodeAsync).not.toHaveBeenCalled()
      expect(mockSetSession).not.toHaveBeenCalled()
    },
  )

  it('reports an auth session error to Sentry', async () => {
    const response = {
      type: 'error',
      errorCode: 'server_error',
      error: null,
      params: {},
      authentication: null,
      url: 'polar://oauth/callback',
    } as const
    mockPromptAsync.mockResolvedValue(response)

    await useOAuth().authenticate()

    expect(Sentry.captureMessage).toHaveBeenCalledWith(
      '[OAuth] auth session failed',
      expect.objectContaining({ level: 'warning' }),
    )
    expect(exchangeCodeAsync).not.toHaveBeenCalled()
    expect(mockSetSession).not.toHaveBeenCalled()
  })
})
