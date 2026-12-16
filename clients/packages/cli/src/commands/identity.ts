import { Effect, Redacted, Schema } from 'effect'
import { Command } from 'effect/cli'
import { AuthError, PolarEnvironment } from '@/schemas/Auth'
import { getIdentity, issueIdentityToken } from '@/services/identity'
import { output, textOnly } from '@/utils/command'
import { production, sandbox } from '@/utils/flags'
import * as ui from '@/utils/ui'

const flags = { sandbox, production }

const Identity = Schema.Struct({
  environment: PolarEnvironment,
  issuer: Schema.String,
  audience: Schema.String,
  subject: Schema.String,
})

const environment = (input: {
  sandbox: boolean
  production: boolean
}): Effect.Effect<PolarEnvironment, AuthError> => {
  if (input.sandbox === input.production) {
    return Effect.fail(
      new AuthError({
        message: 'Pass exactly one of --sandbox or --production.',
      }),
    )
  }
  return Effect.succeed(input.sandbox ? 'sandbox' : 'production')
}

export const identity = Command.make('identity', flags).pipe(
  Command.withDescription(
    'Show the issuer, audience and subject for your workload identity federation policy without issuing a token',
  ),
  Command.withExamples([
    {
      command: 'polar auth identity --sandbox',
      description: 'Show the policy values for your sandbox login',
    },
  ]),
  output({
    result: Identity,
    run: (input) => Effect.flatMap(environment(input), getIdentity),
    render: (identity: typeof Identity.Type) => [
      ui.keyValue([
        ['Environment', identity.environment],
        ['Issuer', identity.issuer],
        ['Audience', identity.audience],
        ['Subject', identity.subject],
      ]),
    ],
  }),
)

export const identityToken = Command.make('identity-token', flags).pipe(
  Command.withDescription(
    'Print a fresh, short-lived ID token from your saved CLI session for workload identity federation. Pass exactly one of --sandbox or --production',
  ),
  Command.withExamples([
    {
      command: 'polar auth identity-token --production',
      description:
        'Request a single-use token for production. Keep the output private',
    },
  ]),
  textOnly({
    reason: 'it prints only the ID token',
    run: (input) => Effect.flatMap(environment(input), issueIdentityToken),
    render: (token) => [Redacted.value(token)],
  }),
)
