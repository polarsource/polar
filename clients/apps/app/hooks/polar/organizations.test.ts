import type { UseQueryOptions } from '@tanstack/react-query'
import { useOrganizations } from './organizations'

const mockCaptureException = jest.fn()
const mockGet = jest.fn()
const mockUseQuery = jest.fn()

jest.mock('@sentry/react-native', () => ({
  captureException: (...args: unknown[]) => mockCaptureException(...args),
}))

jest.mock('@/providers/PolarClientProvider', () => ({
  usePolarClient: () => ({ polar: { GET: mockGet } }),
}))

jest.mock('@/utils/query', () => ({
  queryClient: { invalidateQueries: jest.fn() },
}))

jest.mock('@tanstack/react-query', () => ({
  ...jest.requireActual('@tanstack/react-query'),
  useQuery: (options: unknown) => mockUseQuery(options),
}))

const runOrganizationsQuery = async () => {
  // oxlint-disable-next-line react-hooks/rules-of-hooks
  useOrganizations()
  const options = mockUseQuery.mock.calls[0][0] as UseQueryOptions
  return (options.queryFn as () => Promise<unknown>)()
}

describe('useOrganizations', () => {
  beforeEach(() => {
    jest.clearAllMocks()
  })

  it('does not report 401 responses to Sentry', async () => {
    mockGet.mockResolvedValue({
      error: { detail: 'Unauthorized' },
      response: new Response('{}', { status: 401 }),
    })

    await expect(runOrganizationsQuery()).rejects.toMatchObject({
      name: 'UnauthorizedResponseError',
    })
    expect(mockCaptureException).not.toHaveBeenCalled()
  })

  it('reports unexpected errors to Sentry', async () => {
    mockGet.mockResolvedValue({
      error: { detail: 'Internal Server Error' },
      response: new Response('{}', { status: 500 }),
    })

    await expect(runOrganizationsQuery()).rejects.toBeInstanceOf(Error)
    expect(mockCaptureException).toHaveBeenCalledWith(expect.any(Error), {
      tags: { context: 'useOrganizations' },
    })
  })
})
