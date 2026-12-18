import { Context, DateTime, Effect, Layer, Redacted, Semaphore } from 'effect'
import {
  AuthError,
  environments,
  loginCommand,
  type PolarEnvironment,
  type Session,
} from '@/schemas/Auth'
import { Credentials } from '@/services/credentials'
import { CLIConfig } from '@/services/config'
import { type AnnounceAuthorization, OAuth } from '@/services/oauth'

export interface Credential {
  accessToken: Redacted.Redacted<string>
  source: 'override' | 'keyring'
  session?: Session
}

export interface ResolveOptions {
  savedSessionOnly?: boolean
}

export interface LogoutResult {
  readonly deleted: ReadonlyArray<PolarEnvironment>
  readonly failed: ReadonlyArray<{
    readonly environment: PolarEnvironment
    readonly message: string
  }>
  readonly warning?: string
}

export class Auth extends Context.Service<
  Auth,
  {
    resolve: (
      environment: PolarEnvironment,
      rejectedToken?: Redacted.Redacted<string>,
      options?: ResolveOptions,
    ) => Effect.Effect<Credential, AuthError>
    login: (
      environment: PolarEnvironment,
      newSession: boolean,
      announce: AnnounceAuthorization,
    ) => Effect.Effect<boolean, AuthError>
    logout: (
      targets: ReadonlyArray<PolarEnvironment>,
    ) => Effect.Effect<LogoutResult>
    override: Effect.Effect<boolean>
    environments: Effect.Effect<PolarEnvironment[], AuthError>
  }
>()('Auth') {
  static readonly make = (
    tokenOverride: Effect.Effect<string | undefined> = Effect.sync(
      () => process.env['POLAR_ACCESS_TOKEN'],
    ),
    environmentOverride: Effect.Effect<string | undefined> = Effect.sync(
      () => process.env['POLAR_ENVIRONMENT'],
    ),
  ) =>
    Effect.gen(function* () {
      const store = yield* Credentials
      const config = yield* CLIConfig
      const oauth = yield* OAuth
      const locks = {
        sandbox: yield* Semaphore.make(1),
        production: yield* Semaphore.make(1),
        local: yield* Semaphore.make(1),
      }
      const override = tokenOverride.pipe(
        Effect.map((token) => token !== undefined),
      )
      const overrideEnvironment = Effect.gen(function* () {
        const value = yield* environmentOverride
        if (value === undefined) return 'production' as const
        if (isEnvironment(value)) return value
        return yield* new AuthError({
          message:
            'POLAR_ENVIRONMENT must be "sandbox", "production" or "local".',
        })
      })
      const requireSavedMode = Effect.gen(function* () {
        if (yield* override)
          return yield* new AuthError({
            message: 'Unset POLAR_ACCESS_TOKEN to manage saved sessions.',
          })
      })
      const saved = (
        environment: PolarEnvironment,
        savedSessionOnly: boolean,
      ) =>
        Effect.gen(function* () {
          const session = yield* store.read(environment)
          if (!session)
            return yield* new AuthError({
              message: `Not logged in to ${environment}. Run ${loginCommand(environment)}${savedSessionOnly ? '' : ' or set POLAR_ACCESS_TOKEN'}.`,
            })
          return session
        })
      const resolve = (
        environment: PolarEnvironment,
        rejectedToken?: Redacted.Redacted<string>,
        { savedSessionOnly = false }: ResolveOptions = {},
      ) =>
        Effect.gen(function* () {
          const token = savedSessionOnly ? undefined : yield* tokenOverride
          if (token !== undefined) {
            if (!token.trim())
              return yield* new AuthError({
                message:
                  'POLAR_ACCESS_TOKEN is empty. Supply a valid token or unset it.',
              })
            if (rejectedToken)
              return yield* new AuthError({
                message:
                  'POLAR_ACCESS_TOKEN was rejected. Check its environment and permissions; no saved session was used.',
              })
            return {
              source: 'override' as const,
              accessToken: Redacted.make(token),
            }
          }
          return yield* locks[environment].withPermit(
            Effect.gen(function* () {
              let session = yield* saved(environment, savedSessionOnly)
              const now = yield* DateTime.nowAsDate
              if (
                session.expiresAt <= now.getTime() + 30_000 ||
                (rejectedToken &&
                  Redacted.value(rejectedToken) ===
                    Redacted.value(session.accessToken))
              ) {
                session = yield* oauth.refresh(environment, session)
                yield* store.write(environment, session)
              }
              return {
                source: 'keyring' as const,
                accessToken: session.accessToken,
                session,
              }
            }),
          )
        })
      return Auth.of({
        override,
        resolve,
        environments: Effect.gen(function* () {
          if (yield* override) return [yield* overrideEnvironment]
          const available: PolarEnvironment[] = []
          for (const environment of environments) {
            if (yield* store.read(environment)) available.push(environment)
          }
          return available
        }),
        login: (
          environment: PolarEnvironment,
          newSession: boolean,
          announce: AnnounceAuthorization,
        ) =>
          Effect.gen(function* () {
            yield* requireSavedMode
            if (!newSession && (yield* store.read(environment))) {
              yield* resolve(environment)
              return false
            }
            const session = yield* oauth.login(environment, announce)
            yield* locks[environment].withPermit(
              Effect.gen(function* () {
                yield* store.write(environment, session)
                const selection = yield* config.getActiveOrganization
                if (selection?.environment === environment) {
                  yield* config.setActiveOrganization(undefined)
                }
              }),
            )
            return true
          }),
        logout: (targets: ReadonlyArray<PolarEnvironment>) =>
          Effect.gen(function* () {
            const attempts = yield* Effect.forEach(targets, (environment) =>
              locks[environment].withPermit(store.delete(environment)).pipe(
                Effect.map((removed) => ({
                  environment,
                  removed,
                  message: '',
                })),
                Effect.catch(({ message }) =>
                  Effect.succeed({ environment, removed: false, message }),
                ),
              ),
            )
            const failed = attempts
              .filter(({ message }) => message !== '')
              .map(({ environment, message }) => ({ environment, message }))
            const warning = yield* Effect.gen(function* () {
              const selection = yield* config.getActiveOrganization
              const signedOut =
                selection !== undefined &&
                targets.includes(selection.environment) &&
                failed.every(
                  ({ environment }) => environment !== selection.environment,
                )
              if (signedOut) yield* config.setActiveOrganization(undefined)
              return ''
            }).pipe(Effect.catch(({ message }) => Effect.succeed(message)))
            return {
              deleted: attempts
                .filter(({ removed }) => removed)
                .map(({ environment }) => environment),
              failed,
              ...(warning === '' ? {} : { warning }),
            }
          }),
      })
    })

  static readonly layer = Layer.effect(this, this.make())
}

const isEnvironment = (value: string): value is PolarEnvironment =>
  (environments as readonly string[]).includes(value)
