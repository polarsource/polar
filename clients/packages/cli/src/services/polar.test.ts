import { afterEach, expect, test, vi } from 'vitest'
import { Effect, Fiber, Logger, Redacted, References } from 'effect'
import { TestClock } from 'effect/testing'
import { PolarClientError } from '@polar-sh/sdk'
import type { Polar as PolarSDK } from '@polar-sh/sdk/2026-10'
import { AuthError, type PolarEnvironment } from '@/schemas/Auth'
import { UsedEnvironments } from '@/services/api'
import { Auth, type Credential } from '@/services/auth'
import { Polar } from '@/services/polar'
import {
  fakeAuth,
  keyringCredential,
  overrideCredential,
} from '@/utils/test-utils/services'

type Resolve = (
  environment: PolarEnvironment,
  rejected?: Redacted.Redacted<string>,
) => Effect.Effect<Credential, AuthError>

const polarWith = (resolve: Resolve) =>
  Effect.runPromise(
    Polar.make.pipe(
      Effect.provideService(Auth, Auth.of({ ...fakeAuth().auth, resolve })),
    ),
  )

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('notes the environment even when there is no saved session', async () => {
  const used = new Set<PolarEnvironment>()
  const polar = await polarWith(() =>
    Effect.fail(new AuthError({ message: 'Not logged in to production.' })),
  )
  await Effect.runPromise(
    polar
      .use(() => Promise.resolve('unreachable'), 'production')
      .pipe(Effect.provideService(UsedEnvironments, used), Effect.flip),
  )
  expect([...used]).toEqual(['production'])
})

test('retries a rejected saved token with refreshed credentials in the same environment', async () => {
  const saved = keyringCredential('saved-token')
  const resolve = vi
    .fn<Resolve>()
    .mockReturnValueOnce(Effect.succeed(saved))
    .mockReturnValueOnce(Effect.succeed(keyringCredential('refreshed-token')))
  const polar = await polarWith(resolve)
  const organization = { id: 'org-1', name: 'First', slug: 'first' }
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockResolvedValueOnce(
      Response.json({ detail: 'Unauthorized' }, { status: 401 }),
    )
    .mockResolvedValueOnce(Response.json(organization))
  vi.stubGlobal('fetch', fetch)

  expect(
    await Effect.runPromise(
      polar.use((client) => client.organizations.get('org-1'), 'production'),
    ),
  ).toEqual(organization)
  expect(resolve.mock.calls).toEqual([
    ['production'],
    ['production', saved.accessToken],
  ])
  expect(
    fetch.mock.calls.map(([, init]) =>
      new Headers(init?.headers).get('Authorization'),
    ),
  ).toEqual(['Bearer saved-token', 'Bearer refreshed-token'])
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    'https://api.polar.sh/v1/organizations/org-1',
    'https://api.polar.sh/v1/organizations/org-1',
  ])
})

test.each([
  {
    credential: overrideCredential(),
    status: 401,
    attempts: 1,
    message: 'Authentication rejected',
  },
  {
    credential: keyringCredential(),
    status: 403,
    attempts: 1,
    message: 'Access denied',
  },
  {
    credential: keyringCredential(),
    status: 404,
    attempts: 1,
    message:
      'Not found in sandbox. Check the ID, or run polar auth org to switch if it belongs to another organization.',
  },
  {
    credential: keyringCredential(),
    status: 401,
    attempts: 2,
    message: 'Authentication rejected',
  },
])(
  'bounds retries for $credential.source credentials on HTTP $status',
  async ({ credential, status, attempts, message }) => {
    const resolve = vi.fn<Resolve>(() => Effect.succeed(credential))
    const polar = await polarWith(resolve)
    const request = vi
      .fn<(client: PolarSDK) => Promise<string>>()
      .mockRejectedValue(new PolarClientError(status, undefined))

    await expect(Effect.runPromise(polar.use(request))).rejects.toMatchObject({
      message: expect.stringContaining(message),
      statusCode: status,
    })
    expect(request).toHaveBeenCalledTimes(attempts)
    expect(resolve).toHaveBeenCalledTimes(attempts)
  },
)

test('times out a request that gets no response', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise<Response>(() => {})),
  )
  const polar = await polarWith(() => Effect.succeed(overrideCredential()))
  const error = await Effect.runPromise(
    Effect.gen(function* () {
      const fiber = yield* Effect.forkChild(
        Effect.flip(polar.use((client) => client.organizations.list())),
      )
      yield* TestClock.adjust('5 seconds')
      return yield* Fiber.join(fiber)
    }).pipe(Effect.provide(TestClock.layer())),
  )
  expect([error.message, error.statusCode]).toEqual([
    'The request to the Polar API at sandbox-api.polar.sh timed out after 5s. It may be under heavy load, try again shortly.',
    undefined,
  ])
})

test('preserves refresh failures without retrying the API request', async () => {
  const error = new AuthError({ message: 'Unable to refresh saved session.' })
  const polar = await polarWith((_environment, rejected) =>
    rejected ? Effect.fail(error) : Effect.succeed(keyringCredential()),
  )
  const request = vi
    .fn<(client: PolarSDK) => Promise<string>>()
    .mockRejectedValue(new PolarClientError(401, undefined))

  expect(await Effect.runPromise(polar.use(request).pipe(Effect.flip))).toBe(
    error,
  )
  expect(request).toHaveBeenCalledTimes(1)
})

test.each([
  { organizationId: 'org-1', header: 'org-1' },
  { organizationId: undefined, header: null },
])(
  'sends Polar-Organization only for a scoped request ($organizationId)',
  async ({ organizationId, header }) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValue(Response.json({ id: 'org-1' }))
    vi.stubGlobal('fetch', fetch)
    const polar = await polarWith(() => Effect.succeed(overrideCredential()))
    await Effect.runPromise(
      polar.use((client) => client.organizations.get('org-1'), 'sandbox', {
        organizationId,
      }),
    )
    expect(
      new Headers(fetch.mock.calls[0]![1]?.headers).get('Polar-Organization'),
    ).toBe(header)
  },
)

test.each([
  {
    name: 'a parsed error body',
    rejection: new PolarClientError(409, {
      error: 'ProductNotDeletable',
      detail: 'Archive it instead.',
    }),
    message: 'Archive it instead.',
  },
  {
    name: 'a raw error body',
    rejection: new PolarClientError(
      409,
      '{"error":"ProductNotDeletable","detail":"Archive it instead."}',
    ),
    message: 'Archive it instead.',
  },
  {
    name: 'validation errors',
    rejection: new PolarClientError(422, {
      detail: [
        { loc: ['body', 'prices'], msg: 'Field required', type: 'missing' },
        {
          loc: ['body', 'config', 'body'],
          msg: 'Too long',
          type: 'too_long',
        },
        {
          loc: ['body', 'prices', 0, 'price_amount'],
          msg: 'Input should be a valid integer',
          type: 'int_type',
        },
      ],
    }),
    message:
      'The request is invalid:\n    prices: Field required\n    config.body: Too long\n    prices.0.price_amount: Input should be a valid integer',
  },
  {
    name: 'a JSON list passed to a repeatable ID flag',
    rejection: new PolarClientError(422, {
      detail: [
        {
          loc: ['body', 'benefits', 0],
          msg: 'Input should be a valid UUID, invalid character: found `[` at 1',
          type: 'uuid_parsing',
        },
        {
          loc: ['body', 'percentage', 'custom_products', 0],
          msg: 'Input should be a valid UUID, invalid character: found `[` at 1',
          type: 'uuid_parsing',
        },
        {
          loc: ['body', 'products', 0],
          msg: 'Input should be a valid UUID, invalid length',
          type: 'uuid_parsing',
        },
      ],
    }),
    message:
      'The request is invalid:\n    benefits.0: Input should be a valid UUID, invalid character: found `[` at 1. Repeat --benefits once per ID instead of passing a list, e.g. --benefits <id> --benefits <id>\n    percentage.custom_products.0: Input should be a valid UUID, invalid character: found `[` at 1. Repeat --custom-products once per ID instead of passing a list, e.g. --custom-products <id> --custom-products <id>\n    products.0: Input should be a valid UUID, invalid length',
  },
  {
    name: 'an invoice that was never generated',
    rejection: new PolarClientError(404, {
      error: 'InvoiceDoesNotExist',
      detail: 'No invoice exists for order order-1.',
    }),
    message:
      'No invoice exists for order order-1. Run polar orders generate_invoice <id> to create it, then run polar orders invoice <id> again after a few seconds.',
  },
  {
    name: 'a body without detail',
    rejection: new PolarClientError(422, 'Unprocessable Entity'),
    message: 'The Polar API rejected the request (422): Unprocessable Entity.',
  },
  {
    name: 'an error outside the SDK',
    rejection: new TypeError('fetch failed'),
    message: 'The Polar API request failed: TypeError: fetch failed.',
  },
  {
    name: 'an error that echoes the token',
    rejection: new TypeError(
      "Header 'Authorization' has invalid value: 'Bearer ci-token'",
    ),
    message:
      "The Polar API request failed: TypeError: Header 'Authorization' has invalid value: 'Bearer [redacted]'.",
  },
])('surfaces the API message for $name', async ({ rejection, message }) => {
  const polar = await polarWith(() => Effect.succeed(overrideCredential()))
  const request = vi
    .fn<(client: PolarSDK) => Promise<string>>()
    .mockRejectedValue(rejection)

  await expect(Effect.runPromise(polar.use(request))).rejects.toMatchObject({
    message,
  })
})

test.each([
  {
    name: 'a server error with a plain-text body',
    response: () =>
      Promise.resolve(new Response('Internal Server Error', { status: 500 })),
    message:
      'The Polar API returned an error (500): Internal Server Error. It may be having issues, try again shortly.',
    statusCode: 500,
  },
  {
    name: 'a server error with an HTML body',
    response: () =>
      Promise.resolve(
        new Response(
          '<html><head><title>502 Bad Gateway</title></head><body><h1>502 Bad Gateway</h1></body></html>',
          { status: 502 },
        ),
      ),
    message:
      'The Polar API returned an error (502): 502 Bad Gateway. It may be having issues, try again shortly.',
    statusCode: 502,
  },
  {
    name: 'a server error with a JSON detail',
    response: () =>
      Promise.resolve(
        Response.json({ detail: 'Database unavailable' }, { status: 500 }),
      ),
    message:
      'The Polar API returned an error (500): Database unavailable. It may be having issues, try again shortly.',
    statusCode: 500,
  },
  {
    name: 'a client error with a JSON detail',
    response: () =>
      Promise.resolve(
        Response.json({ detail: 'Invalid limit.' }, { status: 400 }),
      ),
    message: 'Invalid limit.',
    statusCode: 400,
  },
  {
    name: 'a client error with an empty body',
    response: () => Promise.resolve(new Response(null, { status: 400 })),
    message: 'The Polar API rejected the request (400).',
    statusCode: 400,
  },
  {
    name: 'a refused connection',
    response: () =>
      Promise.reject(
        new TypeError(
          'Unable to connect. Is the computer able to access the url?',
        ),
      ),
    message:
      'Could not connect to the Polar API at sandbox-api.polar.sh. Check your connection and try again.',
    statusCode: undefined,
  },
])('reports $name from the SDK', async ({ response, message, statusCode }) => {
  vi.stubGlobal('fetch', vi.fn(response))
  const polar = await polarWith(() => Effect.succeed(overrideCredential()))

  const error = await Effect.runPromise(
    polar.use((client) => client.organizations.list()).pipe(Effect.flip),
  )
  expect([error.message, error.statusCode]).toEqual([message, statusCode])
})

test('logs the failed response at debug level without the token or submitted values', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof globalThis.fetch>().mockResolvedValue(
      Response.json(
        {
          error: 'RequestValidationError',
          detail: [
            {
              loc: ['body', 'email'],
              msg: 'value is not a valid email address',
              type: 'value_error',
              input: 'fake-submitted-secret',
            },
          ],
        },
        { status: 422 },
      ),
    ),
  )
  const polar = await polarWith(() =>
    Effect.succeed(overrideCredential('secret-token')),
  )
  const logs: Array<{
    message: unknown
    annotations: Record<string, unknown>
  }> = []
  const logger = Logger.make(({ message, fiber }) => {
    logs.push({
      message,
      annotations: fiber.getRef(References.CurrentLogAnnotations),
    })
  })

  await Effect.runPromise(
    polar
      .use((client) => client.organizations.list())
      .pipe(
        Effect.flip,
        Effect.provide(Logger.layer([logger])),
        Effect.provideService(References.MinimumLogLevel, 'Debug'),
      ),
  )
  expect(logs).toEqual([
    {
      message: ['Polar API request failed'],
      annotations: {
        environment: 'sandbox',
        api: 'https://sandbox-api.polar.sh',
        failure: 'ApiStatusError',
        timeout: '5s',
        status: 422,
        apiError: 'RequestValidationError',
        message:
          'The request is invalid:\n    email: value is not a valid email address',
      },
    },
  ])
  expect(JSON.stringify(logs)).not.toContain('secret-token')
  expect(JSON.stringify(logs)).not.toContain('fake-submitted-secret')
})

const insufficientScope = {
  error: 'insufficient_scope',
  error_description:
    'The request requires higher privileges than provided by the access token. Any of these scopes grants access: products:write.',
}

test.each([
  {
    name: 'a missing scope on a saved session',
    credential: keyringCredential(),
    body: insufficientScope,
    message:
      'The request requires higher privileges than provided by the access token. Any of these scopes grants access: products:write. Run polar auth login --production --new-session to sign in again with every scope the CLI uses.',
  },
  {
    name: 'a missing scope on POLAR_ACCESS_TOKEN',
    credential: overrideCredential(),
    body: JSON.stringify(insufficientScope),
    message:
      'The request requires higher privileges than provided by the access token. Any of these scopes grants access: products:write. Set POLAR_ACCESS_TOKEN to a token with the required scope.',
  },
  {
    name: 'a refusal with a detail',
    credential: overrideCredential(),
    body: {
      error: 'NotPermitted',
      detail: 'You are not permitted to update this product.',
    },
    message: 'You are not permitted to update this product.',
  },
])('explains $name on HTTP 403', async ({ credential, body, message }) => {
  const polar = await polarWith(() => Effect.succeed(credential))
  const request = vi
    .fn<(client: PolarSDK) => Promise<string>>()
    .mockRejectedValue(new PolarClientError(403, body))

  await expect(
    Effect.runPromise(polar.use(request, 'production')),
  ).rejects.toMatchObject({ message, statusCode: 403 })
})

const notAccessible = {
  error: 'RequestedOrganizationNotAccessible',
  detail: 'The requested organization is not accessible.',
}

test('explains an inaccessible organization in a parsed error body', async () => {
  const polar = await polarWith(() => Effect.succeed(overrideCredential()))
  const request = vi
    .fn<(client: PolarSDK) => Promise<string>>()
    .mockRejectedValue(new PolarClientError(403, notAccessible))

  await expect(
    Effect.runPromise(
      polar.use(request, 'sandbox', { organizationId: 'org-2' }),
    ),
  ).rejects.toMatchObject({
    message:
      'Organization org-2 is not accessible with this credential. Check --org or run polar auth org.',
    statusCode: 403,
  })
})

test('explains an inaccessible organization in a raw API response', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(Response.json(notAccessible, { status: 403 })),
  )
  const polar = await polarWith(() => Effect.succeed(overrideCredential()))
  await expect(
    Effect.runPromise(
      polar.use((client) => client.products.list(), 'sandbox', {
        organizationId: 'org-2',
      }),
    ),
  ).rejects.toThrow('Organization org-2 is not accessible')
})
