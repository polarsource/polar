import { Effect, Predicate, Schema } from 'effect'
import { HttpClientRequest, HttpClientResponse } from 'effect/http'
import { AuthError, loginCommand, type PolarEnvironment } from '@/schemas/Auth'
import { apiOrigin, apiUrl } from '@/services/api'
import { authenticatedClient } from '@/services/client'

const UserInfo = Schema.Struct({ sub: Schema.String.check(Schema.isUUID()) })
const IdentityToken = Schema.Struct({
  id_token: Schema.RedactedFromValue(Schema.NonEmptyString),
})

const requestIdentity = <A>(
  environment: PolarEnvironment,
  request: HttpClientRequest.HttpClientRequest,
  schema: Schema.Codec<A, unknown>,
) =>
  Effect.gen(function* () {
    const client = yield* authenticatedClient(environment, {
      savedSessionOnly: true,
    })
    const response = yield* client.execute(request).pipe(
      Effect.mapError(
        (error) =>
          new AuthError({
            message: Predicate.isTagged(error, 'AuthError')
              ? error.message
              : 'Could not reach the Polar API. Try again.',
          }),
      ),
    )
    if (response.status === 401 || response.status === 403) {
      return yield* new AuthError({
        message: `Sign in again to use your ${environment} identity. Run ${loginCommand(environment)} --new-session.`,
      })
    }
    if (response.status !== 200) {
      return yield* new AuthError({
        message: `The Polar API returned HTTP ${response.status}.`,
      })
    }
    return yield* HttpClientResponse.schemaBodyJson(schema)(response).pipe(
      Effect.mapError(
        (error) =>
          new AuthError({
            message: 'Invalid identity response from the Polar API.',
            cause: error._tag,
          }),
      ),
    )
  }).pipe(Effect.scoped)

export const getIdentity = (environment: PolarEnvironment) =>
  Effect.gen(function* () {
    const { sub } = yield* requestIdentity(
      environment,
      HttpClientRequest.get(yield* apiUrl(environment, '/oauth2/userinfo')),
      UserInfo,
    )
    const origin = yield* apiOrigin(environment)
    return { environment, issuer: origin, audience: origin, subject: sub }
  })

export const issueIdentityToken = (environment: PolarEnvironment) =>
  Effect.gen(function* () {
    const { id_token } = yield* requestIdentity(
      environment,
      HttpClientRequest.post(yield* apiUrl(environment, '/cli/identity-token')),
      IdentityToken,
    )
    return id_token
  })
