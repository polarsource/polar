import { createHmac } from 'node:crypto'
import { Cause, Effect, Exit, Layer, Redacted } from 'effect'
import { Command } from 'effect/cli'
import { beforeEach, expect, test } from 'vitest'
import { identity, identityToken } from '@/commands/identity'
import { Auth } from '@/services/auth'
import { CLIConfig } from '@/services/config'
import { Credentials } from '@/services/credentials'
import { OAuth } from '@/services/oauth'
import { outcomeOf } from '@/services/telemetry'
import { reportedError } from '@/utils/errors'
import { runCli } from '@/utils/test-utils/cli'
import { fakeHttp } from '@/utils/test-utils/http'
import {
  fakeConfig,
  fakeCredentials,
  fakeOAuth,
  session,
} from '@/utils/test-utils/services'

const sandbox = 'https://sandbox-api.polar.sh'
const production = 'https://api.polar.sh'
const local = 'http://127.0.0.1:8000'
const sandboxToken = `POST ${sandbox}/v1/cli/identity-token`
const sub = '019354d6-571b-7cae-9f88-308b27fa548e'

const signedToken = (origin: string, jti: string) => {
  const encode = (value: object) =>
    Buffer.from(JSON.stringify(value)).toString('base64url')
  const claims = {
    sub,
    iss: origin,
    aud: origin,
    type: 'user_identity_assertion',
    jti,
  }
  const input = `${encode({ alg: 'HS256' })}.${encode(claims)}`
  const signature = createHmac('sha256', 'test')
    .update(input)
    .digest('base64url')
  return `${input}.${signature}`
}

let api: ReturnType<typeof fakeHttp>
let store: ReturnType<typeof fakeCredentials>
let oauth: ReturnType<typeof fakeOAuth>

beforeEach(() => {
  api = fakeHttp()
  store = fakeCredentials({
    sandbox: session('sandbox-secret'),
    production: session('production-secret'),
    local: session('local-secret'),
  })
  oauth = fakeOAuth()
})

const makeAuth = (override?: string) =>
  Auth.make(Effect.succeed(override)).pipe(
    Effect.provideService(Credentials, store.credentials),
    Effect.provideService(CLIConfig, fakeConfig().config),
    Effect.provideService(OAuth, oauth.oauth),
  )

const commands = Command.make('auth').pipe(
  Command.withSubcommands([identity, identityToken]),
)

const run = async (...args: string[]) => {
  const cli = runCli(commands, args)
  const exit = await Effect.runPromiseExit(
    cli.effect.pipe(
      Effect.provide(
        Layer.merge(Layer.effect(Auth, makeAuth('override-secret')), api.layer),
      ),
    ),
  )
  expect(cli.terminal()).toBe('')
  expect(oauth.state.logins).toBe(0)
  const stderr = Exit.isFailure(exit)
    ? reportedError(args, Cause.squash(exit.cause))
    : ''
  return { lines: cli.lines, stderr, exit }
}

test.each([
  ['sandbox', sandbox],
  ['production', production],
  ['local', local],
])(
  'uses only the saved %s session and passes through each signed assertion',
  async (environment, origin) => {
    const first = signedToken(origin, 'first')
    const second = signedToken(origin, 'second')
    const tokens = [first, second]
    api.routes[`GET ${origin}/v1/oauth2/userinfo`] = Response.json({
      sub,
      email: 'private@example.com',
    })
    api.routes[`POST ${origin}/v1/cli/identity-token`] = () =>
      Response.json({ id_token: tokens.shift(), expires_in: 300 })

    const policy = await run('identity', `--${environment}`, '--json')
    expect(JSON.parse(policy.lines.join(''))).toEqual({
      environment,
      issuer: origin,
      audience: origin,
      subject: sub,
    })
    for (const token of [first, second]) {
      const result = await run('identity-token', `--${environment}`)
      expect(result.stderr).toBe('')
      expect(result.lines).toEqual([token])
      expect(outcomeOf(result.exit)).toEqual({ outcome: 'success' })
    }
    expect(
      api.requests.map((request) => request.headers.get('Authorization')),
    ).toEqual(Array(3).fill(`Bearer ${environment}-secret`))
    expect(store.state.writes).toBe(0)
  },
)

test('shows the raw subject without exposing credentials or issuing a token', async () => {
  api.routes[`GET ${sandbox}/v1/oauth2/userinfo`] = Response.json({ sub })
  const { lines } = await run('identity', '--sandbox')
  expect(lines.join('\n')).toMatch(new RegExp(`Subject\\s+${sub}`))
  expect(lines.join('\n')).not.toContain('secret')
  expect(api.requests).toHaveLength(1)
})

test.each([[], ['--sandbox', '--production'], ['--production', '--local']])(
  'requires exactly one environment (%s)',
  async (...flags) => {
    const result = await run('identity-token', ...flags)
    expect(result.lines).toEqual([])
    expect(result.stderr).toContain(
      'Pass exactly one of --sandbox or --production',
    )
    expect(store.state.reads).toBe(0)
  },
)

test('never falls back to production or an override after logout', async () => {
  const auth = await Effect.runPromise(makeAuth())
  await Effect.runPromise(auth.logout(['sandbox']))
  const result = await run('identity-token', '--sandbox')
  expect(result.lines).toEqual([])
  expect(result.stderr).toContain('polar auth login --sandbox')
  expect(result.stderr).not.toContain('POLAR_ACCESS_TOKEN')
  expect(api.requests).toHaveLength(0)
})

test.each(['expired', 'rejected'])(
  'refreshes the %s session and saves only the rotated session',
  async (reason) => {
    if (reason === 'expired')
      store.state.sessions.sandbox = session('expired', { expiresAt: 0 })
    const token = signedToken(sandbox, 'after-refresh')
    api.routes[sandboxToken] = (request) =>
      request.headers.get('Authorization') === 'Bearer rotated'
        ? Response.json({ id_token: token })
        : new Response(null, { status: 401 })
    const result = await run('identity-token', '--sandbox')
    expect(result.lines).toEqual([token])
    expect(oauth.state.refreshes).toBe(1)
    expect(store.state.writes).toBe(1)
    expect(Redacted.value(store.state.sessions.sandbox!.accessToken)).toBe(
      'rotated',
    )
  },
)

test('an expired session without a refresh token needs a new login', async () => {
  store.state.sessions.sandbox = session('expired', {
    expiresAt: 0,
    refreshToken: undefined,
  })
  const result = await run('identity-token', '--sandbox')
  expect(result.lines).toEqual([])
  expect(result.stderr).toContain('polar auth login --sandbox --new-session')
  expect(api.requests).toHaveLength(0)
})

test('a session without identity_tokens:write needs a new login', async () => {
  api.routes[sandboxToken] = Response.json(
    { error: 'insufficient_scope' },
    { status: 403 },
  )
  const result = await run('identity-token', '--sandbox')
  expect(result.lines).toEqual([])
  expect(result.stderr).toContain('polar auth login --sandbox --new-session')
  expect(oauth.state.refreshes).toBe(0)
})

test.each([
  [401, 'polar auth login --sandbox --new-session'],
  [503, 'HTTP 503'],
  [200, 'Invalid identity response'],
] as const)(
  'handles HTTP %i without exposing credentials',
  async (status, message) => {
    api.routes[sandboxToken] = Response.json(
      { detail: 'response-secret' },
      { status },
    )
    const result = await run('identity-token', '--sandbox')
    expect(result.lines).toEqual([])
    expect(result.stderr).toContain(message)
    expect(oauth.state.refreshes).toBe(status === 401 ? 1 : 0)
    expect(JSON.stringify(result.exit)).not.toContain('secret')
    expect(JSON.stringify(outcomeOf(result.exit))).not.toContain('secret')
  },
)
