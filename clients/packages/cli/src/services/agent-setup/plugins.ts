import { Effect, Schema, SchemaGetter } from 'effect'
import { HttpClient, HttpClientResponse } from 'effect/http'
import type { ChildProcessSpawner } from 'effect/process'
import {
  AgentSetupError,
  type Client,
  type ClientStatus,
} from '@/schemas/AgentSetup'
import type { Exec, ExecTimeoutError } from '@/services/updater'
import { TOOLKIT_REPOSITORY, fileUrl } from '@/services/agent-setup/skills'

const LIST_TIMEOUT = 5 * 60_000
const FETCH_TIMEOUT = 15_000
const INSTALL_TIMEOUT = 3 * 60_000

const Plugins = Schema.Array(
  Schema.Struct({
    id: Schema.String,
    version: Schema.optional(Schema.String),
    installed: Schema.optional(Schema.Boolean),
  }),
)
const Marketplaces = Schema.Array(Schema.Struct({ name: Schema.String }))

const CodexPlugins = Schema.Struct({
  installed: Schema.Array(
    Schema.Struct({
      pluginId: Schema.String,
      version: Schema.optional(Schema.String),
      installed: Schema.optional(Schema.Boolean),
    }),
  ),
}).pipe(
  Schema.decodeTo(Plugins, {
    decode: SchemaGetter.transform(({ installed }) =>
      installed.map(({ pluginId, ...plugin }) => ({ id: pluginId, ...plugin })),
    ),
    encode: SchemaGetter.forbiddenEncoding,
  }),
)

export interface PluginClient {
  readonly client: Client
  readonly name: string
  readonly binary: string
  readonly plugin: string
  readonly marketplace?: string
  readonly manifest?: string
  readonly login?: string
  readonly plugins: Schema.Codec<typeof Plugins.Type, unknown>
  readonly install: (installed: boolean) => 'install' | 'update' | 'add'
}

export const claude: PluginClient = {
  client: 'claude-code',
  name: 'Claude Code',
  binary: 'claude',
  plugin: 'polar@polar',
  marketplace: 'polar',
  manifest: '.claude-plugin/plugin.json',
  plugins: Plugins,
  install: (installed) => (installed ? 'update' : 'install'),
}

export const codex: PluginClient = {
  client: 'codex',
  name: 'Codex',
  binary: 'codex',
  plugin: 'polar@openai-curated-remote',
  login: 'codex login',
  plugins: CodexPlugins,
  install: () => 'add',
}

const lastLine = (output: string) =>
  output
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .at(-1)

const run = (exec: Exec, command: ReadonlyArray<string>, timeoutMs: number) =>
  exec(command, { timeoutMs }).pipe(
    Effect.catchTag(
      'UpdaterError',
      (error) => new AgentSetupError({ message: error.message }),
    ),
    Effect.filterOrFail(
      (result) => result.code === 0,
      (result) =>
        new AgentSetupError({
          message: `${command.join(' ')} exited with code ${result.code}`,
          hint: lastLine(`${result.stdout}\n${result.stderr}`),
        }),
    ),
    Effect.map((result) => result.stdout),
  )

const runJson = <T>(
  exec: Exec,
  command: ReadonlyArray<string>,
  schema: Schema.Codec<T, unknown>,
) =>
  run(exec, command, LIST_TIMEOUT).pipe(
    Effect.flatMap(Schema.decodeUnknownEffect(Schema.fromJsonString(schema))),
    Effect.catchTag(
      'SchemaError',
      (error) =>
        new AgentSetupError({
          message: `${command.join(' ')} printed an unexpected result`,
          hint: error.message,
        }),
    ),
  )

const pluginCommand = (spec: PluginClient, ...args: ReadonlyArray<string>) => [
  spec.binary,
  'plugin',
  ...args,
]

const installedPlugin = (spec: PluginClient, exec: Exec) =>
  runJson(exec, pluginCommand(spec, 'list', '--json'), spec.plugins).pipe(
    Effect.map((plugins) =>
      plugins.find(
        (plugin) =>
          plugin.installed !== false && plugin.id.toLowerCase() === spec.plugin,
      ),
    ),
  )

const Manifest = Schema.Struct({ version: Schema.String })
const RELEASE = /^\d+\.\d+\.\d+$/

export const latestVersion = (spec: PluginClient) => {
  const { manifest } = spec
  if (manifest === undefined) return Effect.succeed(undefined)
  return Effect.gen(function* () {
    const client = (yield* HttpClient.HttpClient).pipe(
      HttpClient.filterStatusOk,
    )
    const response = yield* client.get(fileUrl(manifest))
    const { version } =
      yield* HttpClientResponse.schemaBodyJson(Manifest)(response)
    return version
  }).pipe(
    Effect.timeoutOrElse({
      duration: FETCH_TIMEOUT,
      orElse: () => Effect.succeed(undefined),
    }),
    Effect.orElseSucceed(() => undefined),
  )
}

const newerThan = (installed: string | undefined, latest: string | undefined) =>
  installed !== undefined &&
  latest !== undefined &&
  RELEASE.test(installed) &&
  RELEASE.test(latest) &&
  Bun.semver.order(latest, installed) === 1
    ? latest
    : undefined

export const detectPlugin = (
  spec: PluginClient,
  exec: Exec,
  executable: string | null,
  latest: Effect.Effect<string | undefined> = Effect.succeed(undefined),
): Effect.Effect<
  ClientStatus,
  never,
  ChildProcessSpawner.ChildProcessSpawner
> => {
  const base = { client: spec.client, name: spec.name }
  if (!executable) {
    return Effect.succeed({ ...base, detected: false, installed: false })
  }
  return Effect.all([installedPlugin(spec, exec), latest], {
    concurrency: 2,
  }).pipe(
    Effect.map(([plugin, newest]): ClientStatus => {
      const update = newerThan(plugin?.version, newest)
      return {
        ...base,
        detected: true,
        installed: plugin !== undefined,
        ...(plugin?.version ? { version: plugin.version } : {}),
        ...(update ? { update } : {}),
      }
    }),
    Effect.catchTag('ExecTimeoutError', () =>
      Effect.succeed<ClientStatus>({
        ...base,
        detected: true,
        installed: false,
        problem: `${spec.name} did not respond within ${LIST_TIMEOUT / 60_000} minutes.`,
      }),
    ),
    Effect.orElseSucceed(
      (): ClientStatus => ({
        ...base,
        detected: true,
        installed: false,
        problem: `Update ${spec.name} to a version with plugin support.`,
      }),
    ),
  )
}

const SIGNED_OUT = /authentication required/i

const signedOut = (
  spec: PluginClient,
  error: AgentSetupError | ExecTimeoutError,
) =>
  spec.login &&
  error._tag === 'AgentSetupError' &&
  SIGNED_OUT.test(error.hint ?? '')
    ? new AgentSetupError({
        message: `${spec.name} is not signed in`,
        hint: `Run ${spec.login}, then run polar agent setup again.`,
      })
    : undefined

export const installPlugin = (
  spec: PluginClient,
  exec: Exec,
  installed: boolean,
) =>
  Effect.gen(function* () {
    const { marketplace } = spec
    if (marketplace) {
      const marketplaces = yield* runJson(
        exec,
        pluginCommand(spec, 'marketplace', 'list', '--json'),
        Marketplaces,
      ).pipe(Effect.orElseSucceed(() => []))
      yield* run(
        exec,
        marketplaces.some(({ name }) => name === marketplace)
          ? pluginCommand(spec, 'marketplace', 'update', marketplace)
          : pluginCommand(spec, 'marketplace', 'add', TOOLKIT_REPOSITORY),
        INSTALL_TIMEOUT,
      )
    }
    const install = pluginCommand(spec, spec.install(installed), spec.plugin)
    yield* run(exec, install, INSTALL_TIMEOUT).pipe(
      Effect.mapError((error) => signedOut(spec, error) ?? error),
    )
    const plugin = yield* installedPlugin(spec, exec).pipe(
      Effect.orElseSucceed(() => undefined),
    )
    if (!plugin) {
      return yield* new AgentSetupError({
        message: `${spec.name} reported success but ${spec.plugin} is not installed`,
        hint: `Run ${install.join(' ')} to see the underlying error.`,
      })
    }
    return plugin.version
  }).pipe(
    Effect.catchTag(
      'ExecTimeoutError',
      ({ message }) => new AgentSetupError({ message }),
    ),
  )
