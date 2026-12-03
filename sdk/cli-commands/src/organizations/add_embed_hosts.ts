// Generated from organizations:add_embed_hosts (2027-01). Do not edit.
import type { Polar } from '@polar-sh/sdk/2027-01'
import { Effect } from 'effect'
import { Argument, Command, Flag } from 'effect/cli'
import { ApiRuntime, ApiCommandError } from '../runtime'
import { fields, data, mergeInput, missingFlags, org } from '../inputs'

type Body = NonNullable<Parameters<Polar['organizations']['addEmbedHosts']>[1]>

export const command = Command.make(
  'add_embed_hosts',
  {
    fields,
    org,
    path: {
      id: Argument.String('id'),
    },
    data,
    input: {
      hosts: Flag.String('hosts')
        .pipe(Flag.atLeast(1))
        .pipe(
          Flag.optional,
          Flag.withDescription(
            "Required. Hosts allowed to embed this organization's checkout. An entry is a host and an optional port, without a scheme: HTTPS is always allowed, and HTTP too for local hosts \u2014 `localhost`, any `.localhost` or `.local` name, and loopback or private addresses. `*.example.com` matches any subdomain, but not `example.com` itself. An app origin such as `chrome-extension://abcdef` carries its scheme, having no host to match on.",
          ),
        ),
    },
  },
  (config) =>
    Effect.gen(function* () {
      const api = yield* ApiRuntime
      const body = mergeInput<Body>(config.data, {
        hosts: config.input.hosts,
      })
      const missing = missingFlags(body, ['hosts'])
      if (missing.length > 0) {
        return yield* new ApiCommandError({
          message: `Missing required ${missing.length > 1 ? 'flags' : 'flag'} ${missing.join(', ')}`,
          hint: 'Example: polar organizations add_embed_hosts <id> --hosts example.com',
        })
      }
      yield* api.execute({
        operationId: 'organizations:add_embed_hosts',
        apiVersion: '2027-01',
        method: 'POST',
        requiresConfirmation: false,
        confirm: false,
        organizationId: config.org,
        fields: config.fields,
        invoke: (client) =>
          client.organizations.addEmbedHosts(config.path.id, body),
      })
    }),
).pipe(
  Command.withDescription(
    "Allow hosts to embed an organization's checkout. (preview, API 2027-01)",
  ),
)
