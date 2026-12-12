import { randomUUID } from 'node:crypto'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { stripVTControlCharacters } from 'node:util'
import {
  Cause,
  Context,
  Effect,
  Exit,
  FileSystem,
  Layer,
  Runtime,
} from 'effect'
import { HttpClient, HttpClientRequest } from 'effect/http'
import { UsedEnvironments } from '@/services/api'
import { HiddenNames, Usage, type UsageValue } from '@/utils/usage'
import { VERSION } from '@/version'

const OPT_OUT_VARIABLE = 'POLAR_CLI_TELEMETRY_OPTOUT'
const ENDPOINT_VARIABLE = 'POLAR_CLI_TELEMETRY_URL'
const PROJECT_KEY_VARIABLE = 'POLAR_CLI_POSTHOG_KEY'
const FORCE_VARIABLE = 'POLAR_CLI_TELEMETRY_FORCE'
export const SENDER_COMMAND = '__telemetry'
const ENDPOINT = 'https://us.i.posthog.com/capture/'
const PROJECT_KEY = 'phc_H2ajVAY4cy0uQpcgN5fzpv8JC3yP8VZOjx2EXiFBbgz'
const EVENT = 'cli_command'
const SEND_TIMEOUT = '5 seconds'

declare const POLAR_CLI_BUILD: string | undefined

type Env = Record<string, string | undefined>

export const Environment = Context.Reference<Env>(
  'polar/Telemetry/Environment',
  { defaultValue: () => process.env },
)

export type BuildKind = 'release' | 'development'

export const Build = Context.Reference<BuildKind>('polar/Telemetry/Build', {
  defaultValue: () =>
    typeof POLAR_CLI_BUILD !== 'undefined' && POLAR_CLI_BUILD === 'release'
      ? 'release'
      : 'development',
})

const agents: ReadonlyArray<readonly [string, RegExp]> = [
  ['claude-code', /^CLAUDECODE$|^CLAUDE_CODE_/],
  ['cursor', /^CURSOR_/],
  ['codex', /^CODEX_/],
  ['opencode', /^OPENCODE_/],
  ['pi', /^PI_CODING_AGENT$/],
  ['gemini-cli', /^GEMINI_CLI$/],
  ['copilot', /^(GITHUB_)?COPILOT_/],
  ['aider', /^AIDER_/],
  ['windsurf', /^WINDSURF_/],
]

const enabled = (value: string | undefined) =>
  value !== undefined && ['1', 'true', 'yes'].includes(value.toLowerCase())

export const isOptedOut = (env: Env) =>
  enabled(env[OPT_OUT_VARIABLE]) || enabled(env['DO_NOT_TRACK'])

export const isCI = (env: Env) =>
  enabled(env['CI']) || env['GITHUB_ACTIONS'] !== undefined

export const isCompiledBinary = (main = Bun.main) =>
  main.startsWith('/$bunfs/') || /^[A-Za-z]:\\~BUN\\/.test(main)

export const detectAgent = (env: Env) => {
  const names = Object.keys(env).filter((name) => env[name])
  const known = agents.find(([, pattern]) =>
    names.some((name) => pattern.test(name)),
  )?.[0]
  return known ?? env['AI_AGENT']?.toLowerCase() ?? undefined
}

interface CommandTree {
  readonly name: string
  readonly subcommands: ReadonlyArray<{
    readonly commands: ReadonlyArray<CommandTree>
  }>
}

export const commandPath = (
  command: CommandTree,
  args: ReadonlyArray<string>,
) => {
  const path = [command.name]
  let current = command
  for (const token of args) {
    const candidates = current.subcommands.flatMap((group) => group.commands)
    if (candidates.length === 0) break
    const next = candidates.find((child) => child.name === token)
    if (!next) continue
    path.push(next.name)
    current = next
  }
  return path
}

export const flagNames = (args: ReadonlyArray<string>) => {
  const end = args.indexOf('--')
  return [
    ...new Set(
      (end === -1 ? args : args.slice(0, end))
        .map((arg) => /^(?:--([a-z][\w-]*)|-([a-z]))(?:=|$)/i.exec(arg))
        .flatMap((match) => match?.[1] ?? match?.[2] ?? []),
    ),
  ]
}

export interface Failure {
  error: string
  errorMessage?: string
  errorCode?: number
}

export interface CommandOutcome extends Partial<Failure> {
  command: string[]
  flags: string[]
  outcome: 'success' | 'failure' | 'interrupted' | 'help'
  durationMs: number
}

const redactions: ReadonlyArray<RegExp> = [
  /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi,
  /\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g,
  /\bBearer\s+\S+/gi,
  /\b(?:polar_|sk_|pk_|rk_|whsec_|ghp_|gho_|ghu_|ghs_|ghr_|github_pat_|glpat-|xox[baprs]-|AIza|ya29\.)[A-Za-z0-9_.-]+/g,
  /\b(?:AKIA|ASIA)[A-Z0-9]{16}\b/g,
  /\b[a-z][a-z0-9+.-]*:\/\/\S+/gi,
  /(?:\/Users|\/home|\/root|\/tmp|\/var|\/private|[A-Za-z]:\\Users)(?:[\\/]\S*|\b)/g,
  /\S+@\S+\.\S+/g,
  /\b\d{1,3}(?:\.\d{1,3}){3}\b/g,
  /\b[A-Za-z0-9_-]{32,}\b/g,
]

const NAME_MINIMUM = 3

export const redact = (text: string, names: Iterable<string> = []) => {
  const scrubbed = redactions.reduce(
    (result, pattern) => result.replace(pattern, '<redacted>'),
    stripVTControlCharacters(text).slice(0, 1000),
  )
  return [...names]
    .filter((name) => name.length >= NAME_MINIMUM)
    .reduce(
      (result, name) => result.replaceAll(name, '<organization>'),
      scrubbed,
    )
    .slice(0, 200)
}

const scrubbed = (usage: Record<string, UsageValue>, names: Iterable<string>) =>
  Object.fromEntries(
    Object.entries(usage).map(([key, value]) => {
      if (typeof value === 'string') return [key, redact(value, names)]
      return [
        key,
        Array.isArray(value)
          ? value.map((item: string) => redact(item, names))
          : value,
      ]
    }),
  )

const field = (value: unknown, key: string): unknown =>
  typeof value === 'object' && value !== null && key in value
    ? (value as Record<string, unknown>)[key]
    : undefined

const usageName = (error: unknown) => {
  const subcommand = field(error, 'subcommand')
  if (typeof subcommand === 'string') {
    return /^[a-z][a-z_-]{0,39}$/.test(subcommand) ? subcommand : undefined
  }
  const name = field(error, 'option') ?? field(error, 'argument')
  return typeof name === 'string' && /^-{0,2}[a-z][\w-]{0,39}$/i.test(name)
    ? name
    : undefined
}

const failureName = (error: unknown, tag: unknown, reasonTag: unknown) => {
  if (tag === undefined) return error instanceof Error ? error.name : 'Unknown'
  return reasonTag === undefined
    ? String(tag)
    : `${String(tag)}:${String(reasonTag)}`
}

export const describeFailure = (error: unknown): Failure => {
  const tag = field(error, '_tag')
  const errors = field(error, 'errors')
  const reason =
    field(error, 'reason') ?? (Array.isArray(errors) ? errors[0] : undefined)
  const reasonTag = field(reason, '_tag')
  const name = failureName(error, tag, reasonTag)
  const message =
    tag === 'ShowHelp'
      ? usageName(reason)
      : [field(error, 'message'), field(error, 'hint')]
          .filter((part): part is string => typeof part === 'string' && !!part)
          .join('\n')
  const code =
    field(error, 'code') ??
    field(error, 'statusCode') ??
    field(field(reason, 'response'), 'status')
  return {
    error: name,
    ...(typeof message === 'string' && message
      ? { errorMessage: message }
      : {}),
    ...(typeof code === 'number' ? { errorCode: code } : {}),
  }
}

const helpFlags = new Set(['help', 'h'])

export const outcomeOf = (
  exit: Exit.Exit<unknown, unknown>,
  flags: ReadonlyArray<string> = [],
): Pick<CommandOutcome, 'outcome' | 'error' | 'errorMessage' | 'errorCode'> => {
  if (Exit.isSuccess(exit)) {
    return {
      outcome: flags.some((flag) => helpFlags.has(flag)) ? 'help' : 'success',
    }
  }
  if (Cause.hasInterruptsOnly(exit.cause)) return { outcome: 'interrupted' }
  const error = Cause.squash(exit.cause)
  if (Runtime.getErrorExitCode(error) === 0) {
    return { outcome: field(error, '_tag') === 'ShowHelp' ? 'help' : 'success' }
  }
  return { outcome: 'failure', ...describeFailure(error) }
}

export interface TelemetryEvent {
  api_key: string
  event: string
  distinct_id: string
  timestamp: string
  properties: Record<string, unknown>
}

export class Sender extends Context.Service<
  Sender,
  { dispatch: (event: TelemetryEvent) => Effect.Effect<void> }
>()('polar/Telemetry/Sender') {}

export class Telemetry extends Context.Service<
  Telemetry,
  { record: (outcome: CommandOutcome) => Effect.Effect<void> }
>()('polar/Telemetry') {
  static readonly make = Effect.gen(function* () {
    const fs = yield* FileSystem.FileSystem
    const sender = yield* Sender
    const env = yield* Environment
    const build = yield* Build
    const used = yield* UsedEnvironments
    const usage = yield* Usage
    const hidden = yield* HiddenNames
    const projectKey = env[PROJECT_KEY_VARIABLE] || PROJECT_KEY
    const active =
      !isOptedOut(env) &&
      (build === 'release' ||
        !!env[ENDPOINT_VARIABLE] ||
        enabled(env[FORCE_VARIABLE]))
    return Telemetry.of({
      record: Effect.fn('Telemetry.record')(
        function* (result: CommandOutcome) {
          if (!active) return
          const id = yield* installId(fs)
          yield* sender.dispatch({
            api_key: projectKey,
            event: EVENT,
            distinct_id: `cli:${id}`,
            timestamp: new Date().toISOString(),
            properties: {
              ...scrubbed(usage, hidden),
              command: result.command.join(' '),
              flags: result.flags,
              outcome: result.outcome,
              error: result.error ?? null,
              error_message:
                result.errorMessage === undefined
                  ? null
                  : redact(result.errorMessage, hidden),
              error_code: result.errorCode ?? null,
              environment: [...used].sort().join(',') || null,
              duration_ms: Math.round(result.durationMs),
              cli_version: VERSION.replace(/^v/, ''),
              os: process.platform,
              arch: process.arch,
              runtime: `bun ${Bun.version}`,
              agent: detectAgent(env) ?? null,
              tty: Boolean(process.stdout.isTTY),
              ci: isCI(env),
              build,
              $process_person_profile: false,
            },
          })
        },
        (effect) => Effect.ignoreCause(effect),
      ),
    })
  })

  static readonly layer = Layer.effect(this, this.make)
}

const stateFile = join(homedir(), '.polar', 'telemetry.json')

const installId = (fs: FileSystem.FileSystem) =>
  Effect.gen(function* () {
    const stored = yield* fs.readFileString(stateFile).pipe(
      Effect.flatMap((raw) =>
        Effect.try(() => JSON.parse(raw) as { installId?: unknown }),
      ),
      Effect.orElseSucceed(() => ({}) as { installId?: unknown }),
    )
    const existing = field(stored, 'installId')
    if (typeof existing === 'string') return existing
    const id = randomUUID()
    yield* fs
      .makeDirectory(dirname(stateFile), { recursive: true })
      .pipe(
        Effect.andThen(
          fs.writeFileString(
            stateFile,
            `${JSON.stringify({ installId: id }, null, 2)}\n`,
          ),
        ),
        Effect.ignore,
      )
    return id
  })

export const send = (event: TelemetryEvent) =>
  Effect.gen(function* () {
    const env = yield* Environment
    const client = yield* HttpClient.HttpClient
    const request = yield* HttpClientRequest.post(
      env[ENDPOINT_VARIABLE] || ENDPOINT,
    ).pipe(HttpClientRequest.bodyJson(event))
    yield* client.execute(request)
  }).pipe(Effect.scoped, Effect.timeout(SEND_TIMEOUT), Effect.ignoreCause)

export const detachedSender = Layer.succeed(
  Sender,
  Sender.of({
    dispatch: (event) =>
      Effect.try(() => {
        const command = isCompiledBinary()
          ? [process.execPath, SENDER_COMMAND]
          : [process.execPath, Bun.main, SENDER_COMMAND]
        const child = Bun.spawn(command, {
          stdin: 'pipe',
          stdout: 'ignore',
          stderr: 'ignore',
        })
        child.stdin.write(JSON.stringify(event))
        child.stdin.end()
        child.unref()
      }).pipe(Effect.ignoreCause),
  }),
)

export const sendFromStdin = Effect.gen(function* () {
  const raw = yield* Effect.tryPromise(() =>
    new Response(Bun.stdin.stream()).text(),
  )
  const event = yield* Effect.try(() => JSON.parse(raw) as TelemetryEvent)
  yield* send(event)
}).pipe(Effect.ignoreCause)
