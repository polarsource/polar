import { Context, Effect, Layer, Schema } from 'effect'
import { AuthError, Session, type PolarEnvironment } from '@/schemas/Auth'

export class Credentials extends Context.Service<
  Credentials,
  {
    read: (
      environment: PolarEnvironment,
    ) => Effect.Effect<Session | undefined, AuthError>
    write: (
      environment: PolarEnvironment,
      session: Session,
    ) => Effect.Effect<void, AuthError>
    delete: (environment: PolarEnvironment) => Effect.Effect<boolean, AuthError>
  }
>()('Credentials') {}

export const layer = Layer.sync(Credentials, () => {
  const entry = (environment: PolarEnvironment) =>
    Effect.tryPromise({
      try: async () => {
        // Load lazily so a missing native keyring doesn't break commands that don't need it.
        const { AsyncEntry } = await import('@napi-rs/keyring')
        return new AsyncEntry('@polar-sh/cli', environment)
      },
      catch: (error) => failure('OS keyring unavailable', error),
    })
  return Credentials.of({
    read: (environment) =>
      Effect.gen(function* () {
        const credentialEntry = yield* entry(environment)
        const value = yield* Effect.tryPromise({
          try: () => credentialEntry.getPassword(),
          catch: (error) =>
            failure(
              `Could not read the saved ${environment} session from the OS keyring`,
              error,
            ),
        })
        if (value == null) return undefined
        return yield* Schema.decodeEffect(Schema.fromJsonString(Session))(
          value,
        ).pipe(
          Effect.mapError(
            (error) =>
              new AuthError({
                message:
                  'Saved session is corrupt or unsupported. Run polar auth logout (with --production if needed), then log in again.',
                cause: error,
              }),
          ),
        )
      }),
    write: (environment, session) =>
      Effect.gen(function* () {
        const value = yield* Schema.encodeEffect(
          Schema.fromJsonString(Session),
        )(session).pipe(
          Effect.mapError(
            (error) =>
              new AuthError({
                message: 'Unable to encode saved session.',
                cause: error,
              }),
          ),
        )
        const credentialEntry = yield* entry(environment)
        yield* Effect.tryPromise({
          try: () => credentialEntry.setPassword(value),
          catch: (error) =>
            failure(
              `Could not save the ${environment} session to the OS keyring`,
              error,
              ' No credentials were written to a file.',
            ),
        })
      }),
    delete: (environment) =>
      Effect.gen(function* () {
        const credentialEntry = yield* entry(environment)
        return yield* Effect.tryPromise({
          try: () => credentialEntry.deleteCredential(),
          catch: (error) =>
            failure(
              `Could not remove the saved ${environment} session from the OS keyring`,
              error,
            ),
        })
      }),
  })
})

const reason = (error: unknown) => {
  const message = error instanceof Error ? error.message : String(error)
  const code =
    typeof error === 'object' && error !== null && 'code' in error
      ? error.code
      : undefined
  return typeof code === 'string' && !message.includes(code)
    ? `${message} (${code})`
    : message
}

const failure = (what: string, error: unknown, note = '') =>
  new AuthError({
    message: `${what}: ${reason(error)}. Unlock your keychain or configure Linux Secret Service. For headless use, supply POLAR_ACCESS_TOKEN.${note}`,
  })
